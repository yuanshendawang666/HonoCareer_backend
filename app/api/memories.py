"""长期记忆路由模块：提供长期记忆开关读写、记忆列表查询与一键清空接口。"""
from fastapi import APIRouter,Request
from app.api.common import User,Limit,Cursor,ok
from app.api.contracts import R,Page,MemorySettingsDTO,MemoryVO
from app.services import memory
router=APIRouter(prefix='/users/me',tags=['长期记忆'])

@router.get('/memory-settings',response_model=R[MemorySettingsDTO])
def settings(request:Request,user:User):
    """查询当前用户的长期记忆开关状态。"""
    return ok(request,memory.settings(request.app.state.db,user['id']))

@router.patch('/memory-settings',response_model=R[MemorySettingsDTO])
def patch(body:MemorySettingsDTO,request:Request,user:User):
    """开启或关闭当前用户的长期记忆功能。"""
    return ok(request,memory.settings(request.app.state.db,user['id'],body.enabled))

@router.get('/memories',response_model=R[Page[MemoryVO]])
def listing(request:Request,user:User,limit:Limit=20,cursor:Cursor=None):
    """分页查询当前用户的长期记忆条目。"""
    return ok(request,memory.listing(request.app.state.db,request.app.state.settings,user['id'],limit,cursor))

@router.delete('/memories',response_model=R[None])
def clear(request:Request,user:User):
    """清空当前用户的全部长期记忆。"""
    memory.clear(request.app.state.db,user['id'])
    return ok(request)
