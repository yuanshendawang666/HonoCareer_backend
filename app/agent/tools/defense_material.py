"""答辩材料候选问题生成工具：汇总已确认材料中的预设问题与各阶段兜底问题，供模型参考。"""
from app.agent.tracing import traceable

@traceable(run_type='retriever',name='tool.defense_material.questions',process_inputs=lambda inputs:{'stage':inputs.get('stage'),'material_count':len((inputs.get('context') or {}).get('materials',[]))})
def questions(context,stage):
    """根据当前答辩阶段与会话材料快照返回最多 10 条候选评委提问。"""
    content=[m['parsedContent'] for m in context.get('materials',[])]
    candidates=[q for m in content for q in m.get('possibleQuestions',[])]
    defaults={'presentation':['请概括研究问题、研究方法与主要成果。'],
              'questioning':['为什么选择这一研究方法？与替代方法相比有哪些优势和局限？','你的实验或案例结果如何支持结论？','如果改变关键假设，你的结论是否仍然成立？'],
              'summary':['请总结课题贡献、当前局限与下一步工作。'],
              'review':['请总结本次答辩中的收获。']}
    texts=(candidates if stage=='questioning' else [])+defaults.get(stage,['请介绍课题背景。'])
    return [{'questionId':f'defense:{stage}:{i}','question':q} for i,q in enumerate(texts[:10])]
