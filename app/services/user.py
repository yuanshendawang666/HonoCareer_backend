"""用户基础资料服务：提供脱敏账号展示及昵称、头像更新。"""
def view(user):
    """将用户数据库记录转换为对外视图，对账号/邮箱执行首字符外打码脱敏。"""
    account = user['account']
    masked = account[:1] + '***' + ('@' + account.split('@',1)[1] if '@' in account else '')
    return {'userId':user['id'],'nickname':user['nickname'],'avatarUrl':user['avatar_url'],'emailMasked':masked,'createdAt':user['created_at']}

def patch(database, user_id, body):
    """按传入字段增量更新用户昵称或头像地址并返回最新用户视图。"""
    fields = body.model_dump(exclude_unset=True)
    mapping = {'nickname':'nickname','avatarUrl':'avatar_url'}
    with database.transaction() as db:
        for name,value in fields.items():
            db.execute(f'UPDATE users SET {mapping[name]}=? WHERE id=?',(value,user_id))
        return view(dict(db.execute('SELECT * FROM users WHERE id=?',(user_id,)).fetchone()))
