"""训练弱项路由模块：提供基于会话证据创建、查询与删除弱项的接口。"""
from typing import Literal
from fastapi import APIRouter,Request
from app.api.common import User,Limit,Cursor,ok
from app.api.contracts import R,Page,WeakPointDTO,WeakPointVO
from app.services import weak_point
router=APIRouter(tags=['面试弱项'])

@router.post('/sessions/{session_id}/weak-points',response_model=R[WeakPointVO])
def create(session_id:str,body:WeakPointDTO,request:Request,user:User):
    """在已完成评分的会话上创建弱项记录并关联具体消息证据。"""
    return ok(request,weak_point.create(request.app.state.db,user['id'],session_id,body))

@router.get('/weak-points',response_model=R[Page[WeakPointVO]])
def listing(request:Request,user:User,mode:Literal['interview','defense']='interview',limit:Limit=20,cursor:Cursor=None):
    """按训练模式分页列出当前用户的历史弱项记录。"""
    return ok(request,weak_point.listing(request.app.state.db,request.app.state.settings,user['id'],limit,cursor,mode))

@router.delete('/weak-points/{weak_point_id}',response_model=R[None])
def delete(weak_point_id:str,request:Request,user:User):
    """删除指定的弱项记录。"""
    weak_point.delete(request.app.state.db,user['id'],weak_point_id)
    return ok(request)
