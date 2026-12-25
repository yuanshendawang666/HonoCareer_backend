"""本地规则演示模型提供方：用于在无 API Key 时跑通联调与测试，明确标注为演示来源。"""
import asyncio
from app.agent.tools.scorecard import demo_scorecard

class DemoProvider:
    """不调用外部云端模型的本地规则演示实现。"""
    name='demo'  # 提供方标识名称（报告中会据此标记为演示评分）
    async def stream(self,messages,context):
        """按当前阶段、路由子智能体角色与候选问题生成演示回复，并分片模拟流式输出。"""
        stage=context['stage']
        answer=context['messages'][-1]['content']
        subagent=context.get('subagent')
        prefix=f'【{subagent.name}】' if subagent else ''
        is_defense=context.get('session',{}).get('mode')=='defense'
        if stage=='review':
            ending='本次模拟答辩已结束' if is_defense else '本次模拟面试已结束'
            text=f'{prefix}{ending}。谢谢你的认真回答，接下来将整理四个维度的表现、回答证据和下一次练习建议。'
        else:
            question=context['questions'][min(context.get('stageTurns',1)-1,len(context['questions'])-1)]['question']
            projects = ((context.get('resume') or {}).get('parsedContent') or {}).get('projects', [])
            if stage == 'experience_followup' and projects:
                project = projects[0]
                question = f"在“{project['name']}”中，你负责了哪项关键工作？"
                if context.get('stageTurns', 1) > 1:
                    results = project.get('achievements') or []
                    question = (f"简历中提到“{results[0]}”，你是如何验证这个结果的？"
                                if results else f"你如何验证自己对“{project['name']}”的贡献？")
            elif not is_defense and context.get('stageTurns',1)>1:
                question='请围绕刚才的经历补充：你个人做出的关键行动是什么，如何判断最终结果？'
            if context.get('ontology'):
                topic = context['ontology']
                anchor = projects[0]['name'] if projects and stage == 'experience_followup' and context.get('stageTurns', 1) == 1 else topic['topic']
                question = f"关于“{anchor}”，{topic['question']}"
            text=f'{prefix}你提到了“{answer[:36]}”。{question}'
        for offset in range(0,len(text),8):
            await asyncio.sleep(0.008)
            yield text[offset:offset+8]
    async def score(self,context):
        """直接返回本地规则计算的演示评分卡。"""
        return demo_scorecard(context)
    async def structure_resume(self, text):
        return {}

    async def structure_material(self,text):
        """按非空行截取演示用的课题名称和大纲列表。"""
        lines=[line.strip() for line in text.splitlines() if line.strip()]
        return {'topic':lines[0][:500],'outline':lines[1:21],
                'warnings':['本地规则演示，仅提取原文，请核对后确认']}
    async def close(self):
        """演示实现无外部连接，关闭操作为空实现。"""
        pass
