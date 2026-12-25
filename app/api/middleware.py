"""HTTP 中间件与限流模块：提供进程内滑动窗口限流器与请求体大小前置拦截中间件。"""
from collections import defaultdict, deque
import json
import time
from app.services.common import ServiceError, uid

class RateLimiter:
    """基于 60 秒滑动时间窗口的单进程内存限流器。"""
    def __init__(self):
        """初始化按限流键分组的请求时间戳双端队列映射。"""
        self.windows=defaultdict(deque)  # 限流键 -> 最近 60 秒内的单调时间戳队列
    def consume(self,key,limit):
        """记录一次访问并检查最近 60 秒内次数是否超限，超限时抛 429 RATE_LIMITED。"""
        stamp=time.monotonic(); window=self.windows[key]
        while window and window[0]<stamp-60: window.popleft()
        if len(window)>=limit: raise ServiceError(429,'RATE_LIMITED','请求过于频繁，请一分钟后重试')
        window.append(stamp)
        if len(self.windows)>10000:
            self.windows=defaultdict(deque,{k:v for k,v in self.windows.items() if v and v[-1]>stamp-60})

class BodyLimitMiddleware:
    """ASGI 请求体体积限制中间件：在 Starlette 落盘解析上传文件前拦截超大请求并返回 413。"""
    def __init__(self,app,max_bytes):
        """绑定下游 ASGI 应用与允许的最大请求体字节数。"""
        self.app,self.max_bytes=app,max_bytes  # 下游 ASGI 应用、最大请求字节上限
    async def __call__(self,scope,receive,send):
        """拦截 POST/PATCH/PUT 请求流并累加字节数，超限直接响应 413，否则缓存后透传下游。"""
        if scope['type']!='http' or scope['method'] not in ('POST','PATCH','PUT'):
            return await self.app(scope,receive,send)
        chunks=[]; size=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect': return
            size+=len(message.get('body',b''))
            if size>self.max_bytes:
                request_id=scope.get('state',{}).get('request_id',uid('req'))
                body=json.dumps({'code':'FILE_TOO_LARGE','message':'请求体超过允许大小','requestId':request_id}).encode()
                await send({'type':'http.response.start','status':413,'headers':[(b'content-type',b'application/json'),(b'content-length',str(len(body)).encode())]})
                await send({'type':'http.response.body','body':body})
                return
            chunks.append(message.get('body',b''))
            if not message.get('more_body',False): break
        delivered=False
        async def bounded_receive():
            """向后续中间件与路由一次性回放已校验大小的完整请求体。"""
            nonlocal delivered
            if not delivered:
                delivered=True
                return {'type':'http.request','body':b''.join(chunks),'more_body':False}
            return await receive()
        await self.app(scope,bounded_receive,send)
