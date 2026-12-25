"""API 层公共依赖与统一响应包装模块：提供 Bearer 鉴权、写操作限流与常用参数类型别名。"""
from typing import Annotated
from fastapi import Depends, Header, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.services.auth import authenticate
from app.services.common import ServiceError

# Bearer 令牌提取器（关闭自动报错，交由 current_user 返回统一中文错误）
bearer=HTTPBearer(auto_error=False)

def current_user(request:Request,credentials:Annotated[HTTPAuthorizationCredentials|None,Depends(bearer)]):
    """FastAPI 依赖项：校验 Bearer 访问令牌，并对非只读请求执行单用户限流。"""
    if not credentials or credentials.scheme.lower()!='bearer':
        raise ServiceError(401,'AUTH_REQUIRED','请使用 Authorization: Bearer <accessToken> 登录')
    user=authenticate(request.app.state.db,request.app.state.settings,credentials.credentials)
    if request.method not in ('GET','HEAD','OPTIONS'):
        request.app.state.limiter.consume('user:'+user['id'],request.app.state.settings.rate_limit)
    return user

# 当前登录用户依赖别名
User=Annotated[dict,Depends(current_user)]
# 分页单页条数查询参数（1~50）
Limit=Annotated[int,Query(ge=1,le=50)]
# 分页签名游标查询参数
Cursor=Annotated[str|None,Query(max_length=2048)]
# 幂等键请求头参数（8~120 字符）
Key=Annotated[str,Header(alias='Idempotency-Key',min_length=8,max_length=120)]

def ok(request,data=None):
    """构造统一的成功 JSON 响应信封 {code, message, data, requestId}。"""
    return {'code':0,'message':'ok','data':data,'requestId':request.state.request_id}
