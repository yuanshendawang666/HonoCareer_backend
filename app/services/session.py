"""训练会话全生命周期服务：负责会话幂等创建、快照固化、标题/模式编辑、结束入队评分与取消中止。"""
import json
from app.agent.subagents import route_subagent
from app.services import profile
from app.services.common import ServiceError, dump, fingerprint, idem_get, idem_put, now, owned, paginate, uid

# 场景英文键到中文标题后缀的映射表
SCENE_LABELS={'employment':'求职','volunteer':'志愿者','club':'社团','thesis':'论文','research':'科研','course':'课程'}

def view(row,db=None,detail=False):
    """拼装会话摘要或详情视图，计算结束标志 isEnded，并关联查询报告状态、总分、活跃回复 ID 及快照内容。"""
    snapshot=json.loads(row['profile_snapshot'])
    report=db.execute('SELECT * FROM reports WHERE session_id=?',(row['id'],)).fetchone() if db else None
    result={'sessionId':row['id'],'title':row['title'],'mode':row['mode'],'scene':row['scene'],
            'status':row['status'],'stage':row['stage'],'isEnded':row['status']!='active' or row['stage']=='review','modality':row['modality'],
            'profileSnapshotVersion':snapshot['version'],'createdAt':row['created_at'],'startedAt':row['created_at'],
            'updatedAt':row['updated_at'],'endedAt':row['ended_at'],'reportId':report['id'] if report else None,
            'reportStatus':('ready' if report['status']=='completed' else 'failed' if report['status']=='failed' else 'pending') if report else None,
            'overallScore':json.loads(report['content'])['overallScore'] if report and report['content'] else None}
    active=db.execute("SELECT id FROM responses WHERE session_id=? AND status IN ('queued','processing','waiting_report') ORDER BY created_at DESC LIMIT 1",(row['id'],)).fetchone() if db else None
    result['activeResponseId']=active['id'] if active else None
    if detail:
        result['materialSnapshots']=[json.loads(r['snapshot']) for r in db.execute('SELECT snapshot FROM session_materials WHERE session_id=? ORDER BY material_id',(row['id'],))]
        first=db.execute('SELECT content FROM messages WHERE session_id=? AND seq=1',(row['id'],)).fetchone()
        result.update(sceneConfig=json.loads(row['scene_config']),profileSnapshot=snapshot,
                      resumeSnapshot=json.loads(row['resume_snapshot']) if row['resume_snapshot'] else None,
                      firstPrompt=first['content'] if first else '',messagesUrl=f"/api/v1/sessions/{row['id']}/messages")
    return result

def create(database,user_id,body,key):
    """双键幂等（Idempotency-Key + clientSessionId）创建会话，固化画像/简历/答辩材料快照并生成开场白。"""
    data=body.model_dump(mode='json'); digest=fingerprint(data)
    with database.transaction() as db:
        resource_id=idem_get(db,user_id,'sessions',key,digest)
        if resource_id: return view(owned(db,'sessions',resource_id,user_id),db,True)
        previous=db.execute('SELECT * FROM sessions WHERE user_id=? AND client_session_id=?',(user_id,body.clientSessionId)).fetchone()
        if previous:
            if previous['request_hash']!=digest:
                raise ServiceError(409,'IDEMPOTENCY_CONFLICT','clientSessionId 已用于不同请求')
            idem_put(db,user_id,'sessions',key,digest,previous['id'])
            return view(dict(previous),db,True)
        snapshot=profile.view(owned(db,'profiles',body.profileId,user_id))
        if snapshot['type']!=('defense' if body.mode=='defense' else body.scene):
            raise ServiceError(422,'PROFILE_TYPE_MISMATCH','画像类型与面试场景不匹配')
        resume_snapshot=None
        if body.resumeId:
            resume=owned(db,'resumes',body.resumeId,user_id)
            if resume['status']!='confirmed':
                raise ServiceError(422,'MATERIAL_NOT_CONFIRMED','请先确认简历解析结果')
            resume_snapshot={'resumeId':resume['id'],'fileName':resume['file_name'],'parsedContent':json.loads(resume['parsed_content'])}
        materials=[]
        for material_id in dict.fromkeys(body.materialIds):
            material=owned(db,'defense_materials',material_id,user_id)
            if material['status']!='confirmed':
                raise ServiceError(422,'MATERIAL_NOT_CONFIRMED','请先确认答辩材料解析结果')
            materials.append({'materialId':material_id,'fileName':material['file_name'],'parsedContent':json.loads(material['parsed_content'])})
        target=body.sceneConfig.topic if body.mode=='defense' else {'employment':body.sceneConfig.targetRole,'volunteer':body.sceneConfig.activityType,'club':body.sceneConfig.targetClub}[body.scene]
        title=f'{target} · {SCENE_LABELS[body.scene]}' + ('答辩' if body.mode=='defense' else '面试')
        title=title[:120]
        resource_id,stamp=uid('sess'),now()
        db.execute('INSERT INTO sessions (id,user_id,client_session_id,request_hash,title,mode,scene,scene_config,profile_snapshot,resume_snapshot,modality,status,stage,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                   (resource_id,user_id,body.clientSessionId,digest,title,body.mode,body.scene,dump(data['sceneConfig']),dump(snapshot),dump(resume_snapshot) if resume_snapshot else None,body.modality,'active','opening',stamp,stamp))
        for material in materials:
            db.execute('INSERT INTO session_materials VALUES (?,?,?)',(resource_id,material['materialId'],dump(material)))
        first=f'你好，欢迎参加{target}的模拟面试。请先用一分钟介绍自己，重点说明与你申请方向相关的经历，以及你希望在本次面试中展示的优势。'
        if body.mode=='defense':
            first=f'你好，欢迎参加《{target}》的模拟答辩。请先陈述选题背景、研究方法、主要成果及你个人的工作。'
        opening_agent=route_subagent(body.mode,body.scene,'opening',1)
        db.execute('INSERT INTO messages (id,session_id,seq,role,kind,content,input_mode,stage,audio_id,created_at,agent_id,agent_name) VALUES (?,?,1,?,?,?,?,?,?,?,?,?)',(uid('msg'),resource_id,'assistant','question',first,'text','opening',None,stamp,opening_agent.id,opening_agent.name))
        idem_put(db,user_id,'sessions',key,digest,resource_id)
        return view(owned(db,'sessions',resource_id,user_id),db,True)

def get(database,user_id,resource_id):
    """获取单条训练会话的完整详情与不可变资料快照。"""
    with database.transaction() as db: return view(owned(db,'sessions',resource_id,user_id),db,True)

def listing(database,settings,user_id,status,limit,cursor,mode='interview'):
    """按训练模式（interview/defense）与可选状态过滤，分页返回历史会话列表。"""
    with database.transaction() as db:
        rows=[view(dict(r),db) for r in db.execute('SELECT * FROM sessions WHERE user_id=? AND mode=?',(user_id,mode)) if not status or r['status']==status]
    return paginate(rows,limit,cursor,f'sessions:{user_id}:{status}:{mode}',settings.jwt_secret,('updatedAt','sessionId'))

def patch(database,user_id,resource_id,body):
    """更新会话标题或对话模态（仅进行中会话允许切换文字/语音模态）。"""
    data=body.model_dump(exclude_unset=True)
    with database.transaction() as db:
        row=owned(db,'sessions',resource_id,user_id)
        if 'modality' in data and row['status']!='active':
            raise ServiceError(409,'SESSION_STATE_CONFLICT','仅进行中的会话可以切换对话方式')
        db.execute('UPDATE sessions SET title=?,modality=?,updated_at=? WHERE id=?',(data.get('title',row['title']),data.get('modality',row['modality']),now(),resource_id))
        return view(owned(db,'sessions',resource_id,user_id),db,True)

def enqueue_report(db,session_id):
    """在当前事务中创建或重置失败的评分报告任务为 queued，并将状态推进至 generating_report。"""
    report=db.execute('SELECT * FROM reports WHERE session_id=?',(session_id,)).fetchone()
    if not report:
        report_id=uid('rpt')
        db.execute('INSERT INTO reports (id,session_id,status,created_at) VALUES (?,?,?,?)',(report_id,session_id,'queued',now()))
    else:
        report_id=report['id']
        if report['status']=='failed':
            db.execute("UPDATE reports SET status='queued',error=NULL WHERE id=?",(report_id,))
    db.execute("UPDATE sessions SET status='generating_report',stage='review',ended_at=COALESCE(ended_at,?),updated_at=? WHERE id=?",(now(),now(),session_id))
    return report_id

def finish(database,user_id,resource_id,reason):
    """结束会话并入队异步生成评分报告，支持对失败报告幂等重跑。"""
    with database.transaction() as db:
        row=owned(db,'sessions',resource_id,user_id)
        if row['status']=='cancelled': raise ServiceError(409,'SESSION_STATE_CONFLICT','已取消的会话不能生成报告')
        pending=db.execute("SELECT 1 FROM responses WHERE session_id=? AND status IN ('queued','processing')",(resource_id,)).fetchone()
        if pending: raise ServiceError(409,'SESSION_STATE_CONFLICT','当前回答正在处理，请完成后结束')
        if row['status'] in ('completed','generating_report'):
            report=db.execute('SELECT id FROM reports WHERE session_id=?',(resource_id,)).fetchone()
            return {'status':row['status'],'reportId':report['id']}
        report_id=enqueue_report(db,resource_id)
        return {'status':'generating_report','reportId':report_id}

def cancel(database,user_id,resource_id):
    """取消进行中的会话，向所有在途回复写入取消错误与 done 事件以中止生成。"""
    from app.services.message import append_event
    with database.transaction() as db:
        row=owned(db,'sessions',resource_id,user_id)
        if row['status']=='cancelled': return {'status':'cancelled','cancelledAt':row['ended_at']}
        if row['status']!='active': raise ServiceError(409,'SESSION_STATE_CONFLICT','仅进行中的会话可以取消')
        stamp=now()
        for response in db.execute("SELECT id FROM responses WHERE session_id=? AND status IN ('queued','processing')",(resource_id,)).fetchall():
            append_event(db,response['id'],'error',{'code':'SESSION_CANCELLED','message':'会话已取消','retryable':False})
            append_event(db,response['id'],'done',{})
            db.execute("UPDATE responses SET status='cancelled' WHERE id=?",(response['id'],))
        db.execute("UPDATE sessions SET status='cancelled',ended_at=?,updated_at=? WHERE id=?",(stamp,stamp,resource_id))
        return {'status':'cancelled','cancelledAt':stamp}

def delete(database,user_id,resource_id):
    """删除已结束或已取消的会话及其级联消息、事件和报告记录。"""
    with database.transaction() as db:
        row=owned(db,'sessions',resource_id,user_id)
        if row['status'] in ('active','generating_report'):
            raise ServiceError(409,'SESSION_STATE_CONFLICT','请先结束或取消会话')
        db.execute('DELETE FROM sessions WHERE id=?',(resource_id,))
