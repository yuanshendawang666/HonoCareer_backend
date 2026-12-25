"""持久化单进程后台任务队列编排器：异步执行回复生成、评分报告与文件解析，SSE 订阅仅读取事件日志表。"""
import asyncio
import json
import logging
from app.agent.prompts import interview_messages
from app.agent.state_machine import transition
from app.agent.subagents import route_subagent
from app.agent.ontology import infer
from app.agent.tools import question_bank, job_description, scorecard
from app.agent.tools.resume_parser import parse_resume
from app.agent.tracing import flush_traces, set_run_context, traceable, warn_if_unavailable
from app.parsers.defense_material import extract_text
from app.api.contracts import DefenseContent
from app.services.common import ServiceError, dump, now, uid
from app.services.message import append_event
from app.services.session import enqueue_report

logger=logging.getLogger(__name__)

class WorkCancelled(Exception):
    """任务已被取消或对应数据库记录已失效时抛出的内部控制异常。"""
    pass

class Orchestrator:
    """Agent 后台任务调度器，最多并发运行 4 个协程任务。"""
    def __init__(self,database,settings,provider):
        """绑定数据库实例、全局配置与大模型提供方，初始化并发任务集合。"""
        self.db,self.settings,self.provider=database,settings,provider  # 数据库、配置、模型适配器
        self.tasks=set()  # 当前正在运行的后台 asyncio.Task 集合
        self.loop_task=None  # 主轮询循环协程句柄

    async def start(self):
        """启动队列前修复上次进程中断遗留的 processing 任务，并拉起后台轮询循环。"""
        warn_if_unavailable()
        with self.db.transaction() as db:
            for row in db.execute("SELECT id FROM responses WHERE status='processing'").fetchall():
                append_event(db,row['id'],'error',{'code':'AGENT_INTERRUPTED','message':'服务重启中断了本轮生成，请重新提交回答','retryable':True})
                append_event(db,row['id'],'done',{})
                db.execute("UPDATE responses SET status='failed' WHERE id=?",(row['id'],))
            db.execute("UPDATE reports SET status='queued' WHERE status='processing'")
            db.execute("UPDATE resumes SET status='queued' WHERE status='processing'")
            db.execute("UPDATE defense_materials SET status='queued' WHERE status='processing'")
        self.loop_task=asyncio.create_task(self.loop())

    async def stop(self):
        """优雅停止轮询循环与全部在途任务，关闭模型连接并在限时内刷出 LangSmith 追踪缓冲。"""
        if self.loop_task:
            self.loop_task.cancel()
            await asyncio.gather(self.loop_task,return_exceptions=True)
        for task in self.tasks: task.cancel()
        await asyncio.gather(*self.tasks,return_exceptions=True)
        await self.provider.close()
        try:
            await asyncio.wait_for(asyncio.to_thread(flush_traces),timeout=5)
        except asyncio.TimeoutError:
            logger.warning('LangSmith flush timed out on shutdown')

    async def loop(self):
        """持续轮询四张任务表的 queued 记录，通过原子状态更新抢占任务并派发协程执行。"""
        while True:
            while len(self.tasks)<4:
                job=None
                with self.db.transaction() as db:
                    for table in ('responses','reports','resumes','defense_materials'):
                        row=db.execute(f"SELECT id FROM {table} WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
                        if row:
                            db.execute(f"UPDATE {table} SET status='processing' WHERE id=? AND status='queued'",(row['id'],))
                            job=(table,row['id']); break
                if not job: break
                task=asyncio.create_task(self.process(*job))
                self.tasks.add(task)
                task.add_done_callback(self.tasks.discard)
            await asyncio.sleep(self.settings.worker_interval)

    async def process(self,table,identifier):
        """按表类型分发单个后台任务，施加总超时保护并统一捕获异常转为失败状态。"""
        try:
            async with asyncio.timeout(self.settings.llm_timeout + (70 if table == 'resumes' else 30)):
                if table=='responses': await self.process_response(identifier)
                elif table=='reports': await self.process_report(identifier)
                elif table=='resumes': await self.process_resume(identifier)
                else: await self.process_material(identifier)
        except WorkCancelled:
            pass
        except asyncio.CancelledError:
            raise
        except Exception as error:
            # Log exception type only; provider exceptions can contain private prompts.
            logger.warning('Work failed: %s %s',table,type(error).__name__)
            message=error.message if isinstance(error,ServiceError) else '处理失败，请稍后重试'
            code=error.code if isinstance(error,ServiceError) else 'AGENT_UNAVAILABLE'
            self.fail(table,identifier,code,message)

    def emit(self,response_id,event,payload):
        """校验回复仍处于 processing 状态后向 events 表追加一条 SSE 事件，若已取消则抛出 WorkCancelled。"""
        with self.db.transaction() as db:
            row=db.execute("SELECT status FROM responses WHERE id=?",(response_id,)).fetchone()
            if not row or row['status']!='processing': raise WorkCancelled()
            append_event(db,response_id,event,payload)

    def context(self,session_id):
        """加载会话的不可变快照（画像、简历、答辩材料）、长期记忆、弱项与完整消息历史。"""
        row=self.db.one('SELECT * FROM sessions WHERE id=?',(session_id,))
        if not row or row['status']=='cancelled': raise WorkCancelled()
        user=self.db.one('SELECT memory_enabled FROM users WHERE id=?',(row['user_id'],))
        memories=self.db.all('SELECT content FROM memories WHERE user_id=? ORDER BY created_at DESC LIMIT 10',(row['user_id'],)) if user['memory_enabled'] else []
        weak=self.db.all('SELECT dimension_key,note FROM weak_points WHERE user_id=? ORDER BY created_at DESC LIMIT 10',(row['user_id'],)) if user['memory_enabled'] else []
        return {'session':row,'scene':row['scene'],'sceneConfig':json.loads(row['scene_config']),
                'profile':json.loads(row['profile_snapshot']),'resume':json.loads(row['resume_snapshot']) if row['resume_snapshot'] else None,
                'materials':[json.loads(r['snapshot']) for r in self.db.all('SELECT snapshot FROM session_materials WHERE session_id=? ORDER BY material_id',(session_id,))],
                'memories':memories,'weakPoints':weak,
                'messages':self.db.all('SELECT * FROM messages WHERE session_id=? ORDER BY seq',(session_id,))}

    @traceable(run_type='chain',name='agent.process_response',process_inputs=lambda inputs:{'response_id':inputs.get('response_id')})
    async def process_response(self,response_id):
        """执行单轮对话核心闭环：推进状态机、路由专职子智能体、调用前置检索工具、流式生成回复并在终局附加结束标志与落盘。"""
        response=self.db.one('SELECT * FROM responses WHERE id=?',(response_id,))
        if not response: raise WorkCancelled()
        context=self.context(response['session_id']); session=context['session']
        answer=context['messages'][-1]['content']
        stage,turns=transition(session['stage'],session['stage_turns'],answer,session['mode'])
        subagent=route_subagent(session['mode'],session['scene'],stage,turns)
        context.update(stage=stage,stageTurns=turns,subagent=subagent)
        set_run_context(
            inputs={'user_answer':answer,'session_id':session['id'],'response_id':response_id},
            metadata={'session_id':session['id'],'mode':session['mode'],'scene':session['scene'],'prev_stage':session['stage'],'next_stage':stage,'stage_turns':turns,'subagent_id':subagent.id,'subagent_name':subagent.name},
            tags=[session['mode'],session['scene'],stage,subagent.id],
        )
        context['ontology'] = infer(context)
        focus = (context['ontology'] or {}).get('focus')
        self.emit(response_id,'thinking',{'agentId':subagent.id,'agentName':subagent.name,'focus':focus})
        tool_call=uid('tool')
        tool_name='defense_material.questions' if session['mode']=='defense' else 'question_bank.search'
        self.emit(response_id,'tool_started',{'toolCallId':tool_call,'toolName':tool_name})
        if session['mode']=='defense':
            from app.agent.tools.defense_material import questions
            context['questions']=questions(context,stage)
        else:
            keywords=context['sceneConfig'].get('targetRole','')+' '+answer
            context['questions']=question_bank.search(session['scene'],stage,keywords)
        self.emit(response_id,'tool_finished',{'toolCallId':tool_call,'toolName':tool_name,'status':'completed','questionIds':[q['questionId'] for q in context['questions']]})
        jd=context['sceneConfig'].get('jobDescription')
        if jd:
            tool_call=uid('tool')
            self.emit(response_id,'tool_started',{'toolCallId':tool_call,'toolName':'job_description.retrieve'})
            context['jd']=job_description.retrieve(jd)
            self.emit(response_id,'tool_finished',{'toolCallId':tool_call,'toolName':'job_description.retrieve','status':'completed'})
        message_id,content=uid('msg'),''
        async for delta in self.provider.stream(interview_messages(context),context):
            if not isinstance(delta,str) or len(content)+len(delta)>12000:
                raise ServiceError(503,'AGENT_UNAVAILABLE','模型回答超出约定长度')
            self.emit(response_id,'message_delta',{'messageId':message_id,'delta':delta,'offset':len(content)})
            content+=delta
        if not content.strip(): raise ServiceError(503,'AGENT_UNAVAILABLE','模型返回空回答，请重试')
        is_ended=stage=='review'
        if is_ended:
            end_marker='【答辩已结束 · 正在为你生成复盘报告】' if session['mode']=='defense' else '【面试已结束 · 正在为你生成复盘报告】'
            if end_marker not in content:
                suffix='\n\n'+end_marker
                self.emit(response_id,'message_delta',{'messageId':message_id,'delta':suffix,'offset':len(content)})
                content+=suffix
        with self.db.transaction() as db:
            current=db.execute('SELECT status FROM responses WHERE id=?',(response_id,)).fetchone()
            if not current or current['status']!='processing': raise WorkCancelled()
            seq=db.execute('SELECT MAX(seq)+1 FROM messages WHERE session_id=?',(session['id'],)).fetchone()[0]
            db.execute('INSERT INTO messages (id,session_id,seq,role,kind,content,input_mode,stage,audio_id,created_at,agent_id,agent_name) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(message_id,session['id'],seq,'assistant','review' if is_ended else 'question',content,'text',stage,None,now(),subagent.id,subagent.name))
            db.execute('UPDATE sessions SET stage=?,stage_turns=?,updated_at=? WHERE id=?',(stage,turns,now(),session['id']))
            if stage!=session['stage']: append_event(db,response_id,'stage_changed',{'stage':stage})
            completed_payload={'messageId':message_id,'content':content,'stage':stage,'agentId':subagent.id,'agentName':subagent.name,'isEnded':is_ended}
            if is_ended:
                completed_payload['endReason']='flow_complete'
            append_event(db,response_id,'message_completed',completed_payload)
            if is_ended:
                enqueue_report(db,session['id'])
                db.execute("UPDATE responses SET status='waiting_report' WHERE id=?",(response_id,))
            else:
                append_event(db,response_id,'done',{})
                db.execute("UPDATE responses SET status='completed' WHERE id=?",(response_id,))
        set_run_context(outputs={'content':content,'agent_name':subagent.name,'agent_id':subagent.id,'stage':stage,'stage_turns':turns,'is_ended':is_ended,'message_id':message_id})

    @traceable(run_type='chain',name='agent.process_report',process_inputs=lambda inputs:{'report_id':inputs.get('report_id')})
    async def process_report(self,report_id):
        """异步生成并校验四维评分报告，完成后唤醒等待报告的 SSE 连接并按开关写入长期记忆。"""
        report=self.db.one('SELECT * FROM reports WHERE id=?',(report_id,))
        if not report: raise WorkCancelled()
        context=self.context(report['session_id'])
        set_run_context(
            inputs={'session_id':report['session_id'],'report_id':report_id},
            metadata={'session_id':report['session_id'],'mode':context['session']['mode'],'scene':context['scene']},
            tags=[context['session']['mode'],context['scene'],'report'],
        )
        result=await scorecard.generate(self.provider,context)
        stamp=now()
        result.update(reportId=report_id,sessionId=report['session_id'],mode=context['session']['mode'],status='completed',generatedAt=stamp)
        set_run_context(outputs={'summary':result.get('summary'),'overallScore':result.get('overallScore'),'weakPointTags':result.get('weakPointTags'),'evaluationSource':result.get('evaluationSource')})
        with self.db.transaction() as db:
            if not db.execute('SELECT 1 FROM reports WHERE id=?',(report_id,)).fetchone(): raise WorkCancelled()
            db.execute("UPDATE reports SET status='completed',content=?,generated_at=? WHERE id=?",(dump(result),stamp,report_id))
            db.execute("UPDATE sessions SET status='completed',updated_at=? WHERE id=?",(stamp,report['session_id']))
            for waiting in db.execute("SELECT id FROM responses WHERE session_id=? AND status='waiting_report'",(report['session_id'],)).fetchall():
                append_event(db,waiting['id'],'report_ready',{'reportId':report_id,'sessionId':report['session_id']})
                append_event(db,waiting['id'],'done',{})
                db.execute("UPDATE responses SET status='completed' WHERE id=?",(waiting['id'],))
            user_id=context['session']['user_id']
            enabled=db.execute('SELECT memory_enabled FROM users WHERE id=?',(user_id,)).fetchone()[0]
            # Store only report-derived dimension tags, never raw passwords or user text.
            if enabled and result['weakPointTags']:
                summary='下次训练重点练习：'+'、'.join(scorecard.dimensions_for(context)[k] for k in result['weakPointTags'])
                db.execute('INSERT INTO memories VALUES (?,?,?,?,?)',(uid('mem'),user_id,report['session_id'],summary,stamp))

    async def process_resume(self,resume_id):
        """在后台线程提取简历文本并解析字段，更新简历状态为待用户校对（review_required）。"""
        row=self.db.one('SELECT * FROM resumes WHERE id=?',(resume_id,))
        if not row: raise WorkCancelled()
        result=await parse_resume(row['file_data'], row['file_name'], self.provider, self.settings)
        with self.db.transaction() as db:
            db.execute("UPDATE resumes SET status='review_required',parsed_content=?,error=NULL,updated_at=? WHERE id=? AND status='processing'",(dump(result),now(),resume_id))

    def fail(self,table,identifier,code,message):
        """将执行失败的后台任务标记为 failed，并向关联的活跃 SSE 流推送错误与 done 结束事件。"""
        with self.db.transaction() as db:
            row=db.execute(f'SELECT * FROM {table} WHERE id=?',(identifier,)).fetchone()
            if not row or row['status'] not in ('processing','waiting_report'): return
            if table=='responses':
                append_event(db,identifier,'error',{'code':code,'message':message,'retryable':True})
                append_event(db,identifier,'done',{})
                db.execute("UPDATE responses SET status='failed' WHERE id=?",(identifier,))
            elif table=='reports':
                db.execute("UPDATE reports SET status='failed',error=? WHERE id=?",(message,identifier))
                db.execute("UPDATE sessions SET status='failed',updated_at=? WHERE id=?",(now(),row['session_id']))
                for waiting in db.execute("SELECT id FROM responses WHERE session_id=? AND status='waiting_report'",(row['session_id'],)).fetchall():
                    append_event(db,waiting['id'],'error',{'code':code,'message':message,'retryable':True})
                    append_event(db,waiting['id'],'done',{})
                    db.execute("UPDATE responses SET status='failed' WHERE id=?",(waiting['id'],))
            else:
                db.execute(f"UPDATE {table} SET status='failed',error=?,updated_at=? WHERE id=?",(message,now(),identifier))

    @traceable(run_type='chain',name='agent.process_material',process_inputs=lambda inputs:{'material_id':inputs.get('identifier')})
    async def process_material(self,identifier):
        """在后台线程提取答辩材料文本并调用模型结构化抽取，校验后写入待校对状态。"""
        row=self.db.one('SELECT * FROM defense_materials WHERE id=?',(identifier,))
        if not row: raise WorkCancelled()
        set_run_context(inputs={'material_id':identifier,'file_name':row['file_name']},metadata={'file_name':row['file_name']},tags=['defense','material'])
        text=await asyncio.to_thread(extract_text,row['file_data'],row['file_name'])
        raw=await self.provider.structure_material(text)
        if isinstance(raw,dict):
            raw={k:v for k,v in raw.items() if k in DefenseContent.model_fields}
        result=DefenseContent.model_validate(raw).model_dump()
        set_run_context(outputs={'topic':result.get('topic',''),'warnings_count':len(result.get('warnings',[]))})
        with self.db.transaction() as db:
            db.execute("UPDATE defense_materials SET status='review_required',parsed_content=?,error=NULL,updated_at=? WHERE id=? AND status='processing'",(dump(result),now(),identifier))
