"""FastAPI 应用入口模块：负责中间件、异常统一包装、路由注册与后台队列生命周期管理。"""
from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI,Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException
from pydantic import ValidationError
from app.api import auth,users,profiles,resumes,defense_materials,sessions,messages,reports,weak_points,memories
from app.api.contracts import ErrorVO
from app.api.middleware import BodyLimitMiddleware,RateLimiter
from app.agent.orchestrator import Orchestrator
from app.config import Settings
from app.db.session import Database
from app.llm.deepseek import DeepSeekProvider
from app.llm.demo import DemoProvider
from app.services.common import ServiceError,uid

logger=logging.getLogger(__name__)

def create_app(settings=None,provider=None):
    """创建并装配 FastAPI 应用实例，支持在测试中注入自定义配置和模型提供方。"""
    settings=settings or Settings.from_env()
    @asynccontextmanager
    async def lifespan(app):
        """应用启停生命周期钩子：初始化数据库与后台 Orchestrator，退出时优雅停止并刷盘。"""
        settings.prepare()
        database=Database(settings.database_path); database.initialize()
        client=provider or (DemoProvider() if settings.llm_provider=='demo' else DeepSeekProvider(settings))
        app.state.db,app.state.settings,app.state.provider=database,settings,client
        app.state.worker=Orchestrator(database,settings,client)
        await app.state.worker.start()
        try: yield
        finally: await app.state.worker.stop()

    application=FastAPI(title='HonoCareer 面试与答辩后端',version='1.1.0',lifespan=lifespan,
                        description='求职、志愿者、社团面试及论文、科研、课程答辩。Bearer 鉴权，JSON R 包装；SSE 为 text/event-stream。',
                        responses={code:{'model':ErrorVO} for code in (400,401,403,404,409,413,415,422,429,500,503)})
    application.state.limiter=RateLimiter()

    @application.exception_handler(ServiceError)
    async def business_error(request,error):
        """统一处理业务异常 ServiceError，转换为标准错误响应体并附带必要响应头。"""
        result={'code':error.code,'message':error.message,'requestId':getattr(request.state,'request_id',uid('req'))}
        if error.details: result['details']=error.details
        return JSONResponse(result,status_code=error.status,headers={'Retry-After':'60'} if error.status==429 else {'WWW-Authenticate':'Bearer'} if error.status==401 else {})

    async def validation_error(request,error):
        """将 FastAPI/Pydantic 参数校验错误整理为字段级明细后返回 400。"""
        details=[{'field':'.'.join(str(x) for x in item['loc']),'reason':item['msg']} for item in error.errors()]
        return await business_error(request,ServiceError(400,'VALIDATION_ERROR','请求参数不符合接口约定',details))
    application.add_exception_handler(RequestValidationError,validation_error)
    application.add_exception_handler(ValidationError,validation_error)

    @application.exception_handler(HTTPException)
    async def http_error(request,error):
        """将框架级 HTTP 异常（如 404/405）转换为统一业务错误结构。"""
        return await business_error(request,ServiceError(error.status_code,'NOT_FOUND' if error.status_code==404 else 'HTTP_ERROR','接口不存在' if error.status_code==404 else '请求方法或格式不支持'))

    @application.exception_handler(Exception)
    async def unknown_error(request,error):
        """兜底捕获未预期异常，仅记录异常类名以防日志泄露敏感内容。"""
        logger.error('Request failed: %s',type(error).__name__)
        return await business_error(request,ServiceError(500,'INTERNAL_ERROR','服务暂时异常，请稍后重试'))

    application.add_middleware(BodyLimitMiddleware,max_bytes=settings.max_file_bytes+512*1024)

    @application.middleware('http')
    async def request_context(request,call_next):
        """为每个请求分配唯一 X-Request-ID，执行认证接口限流并注入安全响应头。"""
        request.state.request_id=uid('req')
        try:
            if request.method=='POST' and request.url.path in ('/api/v1/auth/login','/api/v1/auth/register','/api/v1/auth/refresh'):
                application.state.limiter.consume('auth:'+(request.client.host if request.client else 'unknown'),20)
            response=await call_next(request)
        except ServiceError as error:
            response=await business_error(request,error)
        response.headers['X-Request-ID']=request.state.request_id
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        if request.url.path.startswith('/api/'):
            response.headers.setdefault('Cache-Control','no-store')
        return response

    application.add_middleware(CORSMiddleware,allow_origins=list(settings.allowed_origins),allow_credentials=False,
                               allow_methods=['GET','POST','PATCH','DELETE'],allow_headers=['Authorization','Content-Type','Idempotency-Key','Last-Event-ID'],expose_headers=['X-Request-ID','Retry-After'])
    for module in (auth,users,profiles,resumes,defense_materials,sessions,messages,reports,weak_points,memories):
        application.include_router(module.router,prefix='/api/v1')

    @application.get('/health',tags=['服务状态'])
    def health(request:Request):
        """健康检查接口：返回数据库连通状态、当前模型提供方及注册开关状态。"""
        database_ok=bool(request.app.state.db.one('SELECT 1 AS ok'))
        return {'code':0,'message':'ok','data':{'status':'ok' if database_ok else 'degraded','provider':request.app.state.provider.name,
                'llmConfigured':request.app.state.provider.name=='demo' or bool(settings.deepseek_api_key),'registrationEnabled':settings.registration_enabled},'requestId':request.state.request_id}

    return application

# 默认 ASGI 应用实例（供 uvicorn app.main:app 启动使用）
app=create_app()
