"""业务服务公共工具模块：提供统一异常、时间戳、ID 生成、归属权校验、幂等控制与签名游标分页。"""
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import uuid

class ServiceError(Exception):
    """标准业务异常类，携带 HTTP 状态码、业务错误码、提示信息与可选明细。"""
    def __init__(self, status, code, message, details=None):
        """初始化异常字段并传递给 Exception 基类。"""
        self.status, self.code, self.message, self.details = status, code, message, details  # HTTP状态码、错误码、文案、明细
        super().__init__(message)

def now():
    """返回精确到微秒的 UTC ISO-8601 时间字符串。"""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def uid(prefix):
    """生成带业务前缀的全局唯一随机 ID（如 usr_、sess_、msg_）。"""
    return prefix + "_" + uuid.uuid4().hex

def dump(value):
    """将对象序列化为键有序、无多余空格的紧凑 UTF-8 JSON 字符串（便于哈希指纹比对）。"""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

def fingerprint(value):
    """计算任意可 JSON 序列化对象的 SHA-256 摘要，用于幂等请求内容一致性校验。"""
    return hashlib.sha256(dump(value).encode()).hexdigest()

def owned(db, table, resource_id, user_id):
    """查询指定白名单表中的资源并校验归属于当前用户，不存在或越权统一抛 404。"""
    assert table in {"profiles", "resumes", "sessions", "weak_points", "defense_materials"}
    row = db.execute(f"SELECT * FROM {table} WHERE id=? AND user_id=?", (resource_id, user_id)).fetchone()
    if row is None:
        raise ServiceError(404, "NOT_FOUND", "资源不存在或不可访问")
    return dict(row)

def idem_get(db, user, scope, key, digest):
    """查询幂等键记录：命中且请求指纹一致则返回原资源 ID，指纹不一致则抛 409 冲突。"""
    if not key:
        return None
    row = db.execute("SELECT * FROM idempotency WHERE user_id=? AND scope=? AND key=?", (user, scope, key)).fetchone()
    if row and row['request_hash'] != digest:
        raise ServiceError(409, "IDEMPOTENCY_CONFLICT", "同一幂等键不能用于不同请求")
    return row['resource_id'] if row else None

def idem_put(db, user, scope, key, digest, resource_id):
    """在当前事务内持久化一条新的幂等键与资源 ID 映射记录。"""
    if key:
        db.execute("INSERT INTO idempotency VALUES (?,?,?,?,?)", (user, scope, key, digest, resource_id))

def paginate(rows, limit, cursor, scope, secret, sort_fields=("updatedAt", "id")):
    """按指定字段倒序执行基于 HMAC-SHA256 防篡改签名游标的分页切片。"""
    def sort_key(row):
        """提取单条记录用于稳定排序与游标定位的复合键元组。"""
        return tuple(row[k] for k in sort_fields)
    rows.sort(key=sort_key, reverse=True)
    if cursor:
        try:
            raw, signature = cursor.split(".")
            expected = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError()
            token = json.loads(base64.urlsafe_b64decode(raw + '=' * (-len(raw) % 4)))
            if token['scope'] != scope:
                raise ValueError()
            rows = [row for row in rows if sort_key(row) < tuple(token['key'])]
        except (ValueError, KeyError, TypeError, json.JSONDecodeError):
            raise ServiceError(400, "VALIDATION_ERROR", "游标无效，请重新加载列表") from None
    selected, has_more = rows[:limit], len(rows) > limit
    next_cursor = None
    if has_more:
        raw = base64.urlsafe_b64encode(dump({'scope':scope,'key':sort_key(selected[-1])}).encode()).decode().rstrip('=')
        next_cursor = raw + '.' + hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return {'items': selected, 'nextCursor': next_cursor, 'hasMore': has_more}
