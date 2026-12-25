"""服务端强控的训练阶段状态机：定义面试与答辩的有限阶段及证据不足时的追问转移规则。"""
import re
# 面试模式六阶段顺序
STAGES=('opening','self_introduction','experience_followup','situational_questions','candidate_questions','review')
# 阶段英文键到中文展示名的映射表
LABELS=dict(zip(STAGES,('开场','自我介绍','经历追问','情景提问','反问','复盘')))

# 答辩模式五阶段顺序
DEFENSE_STAGES=('opening','presentation','questioning','summary','review')
LABELS.update(presentation='课题陈述',questioning='评委提问',summary='答辩总结')

# 面试核心阶段保底轮次（若最后一轮仍缺少证据，可再追加 1 轮追问）
MIN_INTERVIEW_TURNS={'experience_followup':3,'situational_questions':2}

def transition(stage,stage_turns,answer,mode='interview'):
    """依据当前阶段、本阶段已进行轮次和用户回答计算下一阶段及轮次（核心阶段多轮深挖，证据不足可再追加 1 轮）。"""
    if mode=='defense':
        if stage not in DEFENSE_STAGES: raise ValueError('Unknown defense stage')
        if stage=='questioning' and stage_turns<3: return stage,stage_turns+1
        return DEFENSE_STAGES[min(DEFENSE_STAGES.index(stage)+1,len(DEFENSE_STAGES)-1)],1
    if stage not in STAGES: raise ValueError('Unknown stage')
    lacks_evidence=len(answer)<100 or not re.search(r'\d|结果|最终|因此|改进|完成|影响',answer)
    if stage in MIN_INTERVIEW_TURNS:
        min_turns=MIN_INTERVIEW_TURNS[stage]
        if stage_turns<min_turns or (stage_turns==min_turns and lacks_evidence):
            return stage,stage_turns+1
    return STAGES[min(STAGES.index(stage)+1,len(STAGES)-1)],1
