"""当前用户信息路由模块：提供个人基础信息查看与修改接口。"""
from fastapi import APIRouter,Request
from app.api.common import User,ok
from app.api.contracts import R,UserPatchDTO,UserVO
from app.services import user as service
router=APIRouter(prefix='/users',tags=['用户'])

@router.get('/me',response_model=R[UserVO])
def get(request:Request,user:User):
    """获取当前登录用户的脱敏个人资料。"""
    return ok(request,service.view(user))

@router.patch('/me',response_model=R[UserVO])
def patch(body:UserPatchDTO,request:Request,user:User):
    """更新当前用户的昵称或头像地址。"""
    return ok(request,service.patch(request.app.state.db,user['id'],body))
