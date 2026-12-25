"""训练弱项服务：支持在完成报告后关联具体消息证据标记弱项，并按模式分页管理。"""
import json
from app.services.common import ServiceError, dump, now, owned, paginate, uid

def view(row):
    """将 weak_points 表记录格式化为对外弱项视图字典。"""
    return {'weakPointId':row['id'],'sessionId':row['session_id'],'mode':row.get('mode','interview'),'dimensionKey':row['dimension_key'],
            'messageIds':json.loads(row['message_ids']),'note':row['note'],'createdAt':row['created_at']}

def create(database,user_id,session_id,body):
    """校验维度合法性、会话已完成状态与消息归属后幂等创建弱项标记。"""
    with database.transaction() as db:
        session=owned(db,'sessions',session_id,user_id)
        from app.agent.tools.scorecard import DIMENSIONS,DEFENSE_DIMENSIONS
        allowed=DEFENSE_DIMENSIONS if session['mode']=='defense' else DIMENSIONS
        if body.dimensionKey not in allowed: raise ServiceError(422,'INVALID_DIMENSION','评分维度与会话模式不匹配')
        if session['status']!='completed': raise ServiceError(409,'SESSION_STATE_CONFLICT','请在报告完成后标记弱项')
        for message_id in body.messageIds:
            if not db.execute('SELECT 1 FROM messages WHERE id=? AND session_id=?',(message_id,session_id)).fetchone():
                raise ServiceError(422,'INVALID_EVIDENCE','证据消息不属于当前会话')
        previous=db.execute('SELECT * FROM weak_points WHERE session_id=? AND dimension_key=? AND message_ids=? AND note=?',(session_id,body.dimensionKey,dump(body.messageIds),body.note)).fetchone()
        if previous: return view({**dict(previous),'mode':session['mode']})
        resource_id=uid('wp')
        db.execute('INSERT INTO weak_points VALUES (?,?,?,?,?,?,?)',(resource_id,session_id,user_id,body.dimensionKey,dump(body.messageIds),body.note,now()))
        return view({**owned(db,'weak_points',resource_id,user_id),'mode':session['mode']})

def listing(database,settings,user_id,limit,cursor,mode='interview'):
    """按会话模式（interview/defense）分页查询当前用户的弱项记录。"""
    rows=[view(r) for r in database.all('SELECT w.*,s.mode FROM weak_points w JOIN sessions s ON s.id=w.session_id WHERE w.user_id=? AND s.mode=?',(user_id,mode))]
    return paginate(rows,limit,cursor,f'weak-points:{user_id}:{mode}',settings.jwt_secret,('createdAt','weakPointId'))

def delete(database,user_id,resource_id):
    """删除当前用户拥有的指定弱项记录。"""
    with database.transaction() as db:
        owned(db,'weak_points',resource_id,user_id)
        db.execute('DELETE FROM weak_points WHERE id=?',(resource_id,))
