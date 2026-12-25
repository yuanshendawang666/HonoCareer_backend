"""训练会话路由模块：提供面试与答辩会话的创建、查询、编辑、结束评分、取消与删除接口。"""
from typing import Literal
from fastapi import APIRouter,Request
from app.api.common import User,Limit,Cursor,Key,ok
from app.api.contracts import R,Page,SessionCreateDTO,SessionPatchDTO,SessionVO,FinishDTO,FinishVO,CancelVO
from app.services import session
router=APIRouter(prefix='/sessions',tags=['面试会话'])

@router.post('',response_model=R[SessionVO])
def create(body:SessionCreateDTO,request:Request,user:User,idempotency_key:Key):
    """幂等创建模拟面试或模拟答辩会话，固化资料快照并返回开场提问。"""
    return ok(request,session.create(request.app.state.db,user['id'],body,idempotency_key))

@router.get('',response_model=R[Page[SessionVO]])
def listing(request:Request,user:User,mode:Literal['interview','defense']='interview',status:Literal['active','generating_report','completed','failed','cancelled']|None=None,limit:Limit=20,cursor:Cursor=None):
    """按模式与状态筛选并分页查询历史训练会话。"""
    return ok(request,session.listing(request.app.state.db,request.app.state.settings,user['id'],status,limit,cursor,mode))

@router.get('/{session_id}',response_model=R[SessionVO])
def get(session_id:str,request:Request,user:User):
    """获取单条训练会话的完整详情、资料快照及报告状态。"""
    return ok(request,session.get(request.app.state.db,user['id'],session_id))

@router.patch('/{session_id}',response_model=R[SessionVO])
def patch(session_id:str,body:SessionPatchDTO,request:Request,user:User):
    """修改会话标题或切换进行中会话的交互模态。"""
    return ok(request,session.patch(request.app.state.db,user['id'],session_id,body))

@router.post('/{session_id}/finish',response_model=R[FinishVO])
def finish(session_id:str,body:FinishDTO,request:Request,user:User):
    """结束训练会话并触发异步四维评分报告生成。"""
    return ok(request,session.finish(request.app.state.db,user['id'],session_id,body.reason))

@router.post('/{session_id}/cancel',response_model=R[CancelVO])
def cancel(session_id:str,request:Request,user:User):
    """取消进行中的会话并中止正在生成的 AI 回复。"""
    return ok(request,session.cancel(request.app.state.db,user['id'],session_id))

@router.delete('/{session_id}',response_model=R[None])
def delete(session_id:str,request:Request,user:User):
    """删除已结束或已取消的历史会话记录。"""
    session.delete(request.app.state.db,user['id'],session_id)
    return ok(request)
