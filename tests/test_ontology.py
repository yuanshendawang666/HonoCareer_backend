from app.agent.ontology import infer
from app.agent.prompts import interview_messages
from app.agent.subagents import route_subagent
from tests.conftest import session, send, events


def test_inheritance_and_history():
    ctx = dict(stage='experience_followup', stageTurns=1,
               subagent=route_subagent('interview','employment','experience_followup',1),
               messages=[dict(role='user',content='我用 Redis 优化了接口')])
    hint = infer(ctx)
    assert (hint['topic'], hint['concept'], hint['focus']) == ('Redis','缓存','缓存一致性')
    ctx['ontology'] = hint
    assert hint['question'] in interview_messages(ctx)[1]['content']
    ctx['messages'].append(dict(role='assistant',content=hint['question']))
    assert infer(ctx)['focus'] == '性能验证'
    ctx['messages'].append(dict(role='user',content='我更新缓存后检查了命中率'))
    assert infer(ctx) is None
    ctx['stage'] = 'review'
    assert infer(ctx) is None


def test_defense_material_routing():
    ctx = dict(stage='questioning',messages=[dict(role='user', content='请继续')],
               materials=[dict(parsedContent=dict(topic='校园能耗预测'))])
    for turn, focus in enumerate(['方法选择','对照基线','适用边界'],1):
        ctx['subagent'] = route_subagent('defense','thesis','questioning',turn)
        assert infer(ctx)['focus'] == focus
        assert infer(ctx)['source'] == '材料'
    ctx['materials'] = []
    assert infer(ctx) is None


def test_end_to_end_ontology(client,auth):
    sid = session(client,auth)['sessionId']
    for answer in ['您好','我使用 Redis 优化响应速度']:
        rid = send(client,auth,sid,answer)['responseId']
        journal = events(client,auth,sid,rid)
    payloads = {e['event']:e['data']['payload'] for e in journal}
    assert payloads['thinking']['focus'] == '缓存一致性'
    assert payloads['thinking']['agentId'] == 'interview_domain'
    assert '旧值' in payloads['message_completed']['content']
