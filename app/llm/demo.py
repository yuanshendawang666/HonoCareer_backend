"""Explicit local demo mode. Never masquerades as a cloud model."""
import asyncio
from app.agent.tools.scorecard import demo_scorecard

class DemoProvider:
    name='demo'
    async def stream(self,messages,context):
        stage=context['stage']
        answer=context['messages'][-1]['content']
        if stage=='review':
            text='本次模拟面试已结束。谢谢你的认真回答，接下来将整理四个维度的表现、回答证据和下一次练习建议。'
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
            elif context.get('stageTurns',1)>1:
                question='请围绕刚才的经历补充：你个人做出的关键行动是什么，如何判断最终结果？'
            text=f'你提到了“{answer[:36]}”。{question}'
        for offset in range(0,len(text),8):
            await asyncio.sleep(0.008)
            yield text[offset:offset+8]
    async def score(self,context):
        return demo_scorecard(context)
    async def structure_resume(self, text):
        return {}

    async def structure_material(self,text):
        lines=[line.strip() for line in text.splitlines() if line.strip()]
        return {'topic':lines[0][:500],'outline':lines[1:21],
                'warnings':['本地规则演示，仅提取原文，请核对后确认']}
    async def close(self):
        pass
