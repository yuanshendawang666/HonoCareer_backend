"""账号认证与令牌管理服务：实现 PBKDF2 密码哈希、JWT 访问令牌签发及刷新令牌原子轮换。"""
import hashlib
import hmac
import secrets
import sqlite3
import time
import jwt
from app.services.common import ServiceError, now, uid

def hash_password(password, salt=None):
    """使用 60 万轮 PBKDF2-SHA256 与随机盐值对明文密码进行单向哈希。"""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 600000).hex()
    return f'pbkdf2_sha256${salt}${digest}'

def verify_password(password, encoded):
    """以常量时间比对明文密码与已存储的 PBKDF2 哈希串是否匹配。"""
    try:
        _, salt, _ = encoded.split('$')
        return hmac.compare_digest(hash_password(password, salt), encoded)
    except ValueError:
        return False

def register(database, settings, body):
    """注册新用户账号（账号不区分大小写），关闭注册或账号重复时抛出对应业务异常。"""
    if not settings.registration_enabled:
        raise ServiceError(403,'REGISTRATION_DISABLED','当前未开放注册')
    user_id = uid('usr')
    password_hash = hash_password(body.password)
    try:
        with database.transaction() as db:
            db.execute('INSERT INTO users (id,account,password_hash,nickname,created_at) VALUES (?,?,?,?,?)', (user_id,body.account.casefold(),password_hash,body.nickname,now()))
    except sqlite3.IntegrityError:
        raise ServiceError(409,'ACCOUNT_EXISTS','账号已存在，请直接登录') from None
    return {'userId':user_id}

def token_pair(db, settings, user_id, auth_id=None):
    """签发一对新的 JWT 访问令牌与随机刷新令牌，并原子更新 auth_sessions 记录。"""
    auth_id = auth_id or uid('login')
    refresh = secrets.token_urlsafe(48)
    digest = hashlib.sha256(refresh.encode()).hexdigest()
    db.execute('INSERT INTO auth_sessions VALUES (?,?,?,?,0) ON CONFLICT(id) DO UPDATE SET refresh_hash=excluded.refresh_hash,expires_at=excluded.expires_at', (auth_id,user_id,digest,time.time()+settings.refresh_ttl))
    issued = int(time.time())
    access = jwt.encode({'sub':user_id,'sid':auth_id,'iat':issued,'exp':issued+settings.access_ttl,'iss':'honocareer','aud':'honocareer-client'},settings.jwt_secret,algorithm='HS256')
    return {'accessToken':access,'refreshToken':refresh,'expiresIn':settings.access_ttl}

# 账号不存在时用于占位校验的虚拟哈希，防止通过响应耗时枚举已注册账号
_DUMMY_HASH = hash_password('dummy-password')

def login(database, settings, body):
    """校验账号密码并创建新的登录会话，返回双令牌及用户基础信息。"""
    user = database.one('SELECT * FROM users WHERE account=?',(body.account.casefold(),))
    valid = verify_password(body.password, user['password_hash'] if user else _DUMMY_HASH)
    if not user or not valid:
        raise ServiceError(401,'AUTH_INVALID_CREDENTIALS','账号或密码错误')
    with database.transaction() as db:
        result = token_pair(db,settings,user['id'])
    result['user'] = {'userId':user['id'],'nickname':user['nickname']}
    return result

def refresh(database, settings, token):
    """校验未撤销且未过期的刷新令牌并原子轮换为新令牌对。"""
    digest = hashlib.sha256(token.encode()).hexdigest()
    with database.transaction() as db:
        row = db.execute('SELECT * FROM auth_sessions WHERE refresh_hash=? AND revoked=0 AND expires_at>?',(digest,time.time())).fetchone()
        if not row:
            raise ServiceError(401,'AUTH_REQUIRED','刷新令牌已失效，请重新登录')
        return token_pair(db,settings,row['user_id'],row['id'])

def authenticate(database, settings, token):
    """解析并验证 Bearer JWT 及其对应的 auth_sessions 会话有效性，返回当前用户记录。"""
    try:
        claims = jwt.decode(token,settings.jwt_secret,algorithms=['HS256'],issuer='honocareer',audience='honocareer-client',options={'require':['exp','iat','sub','sid']})
    except jwt.ExpiredSignatureError:
        raise ServiceError(401,'TOKEN_EXPIRED','登录已过期，请刷新令牌') from None
    except jwt.InvalidTokenError:
        raise ServiceError(401,'AUTH_REQUIRED','无效的访问令牌') from None
    row = database.one('SELECT u.*, a.id AS auth_id FROM users u JOIN auth_sessions a ON a.user_id=u.id WHERE u.id=? AND a.id=? AND a.revoked=0 AND a.expires_at>?',(claims['sub'],claims['sid'],time.time()))
    if not row:
        raise ServiceError(401,'AUTH_REQUIRED','登录已失效，请重新登录')
    return row

def logout(database, user):
    """撤销当前设备对应的登录会话，使关联令牌立即失效。"""
    with database.transaction() as db:
        db.execute('UPDATE auth_sessions SET revoked=1 WHERE id=?',(user['auth_id'],))

def change_password(database, user, old_password, new_password):
    """校验原密码后更新为新密码，并强制撤销该用户在全部设备上的登录会话。"""
    if old_password == new_password:
        raise ServiceError(400, 'PASSWORD_UNCHANGED', '新密码不能与原密码相同')
    with database.transaction() as db:
        row = db.execute('SELECT password_hash FROM users WHERE id=?', (user['id'],)).fetchone()
        if row is None:
            raise ServiceError(404, 'NOT_FOUND', '账号不存在')
        if not verify_password(old_password, row['password_hash']):
            raise ServiceError(400, 'OLD_PASSWORD_WRONG', '原密码错误')
        db.execute('UPDATE users SET password_hash=? WHERE id=?', (hash_password(new_password), user['id']))
        db.execute('UPDATE auth_sessions SET revoked=1 WHERE user_id=?', (user['id'],))
