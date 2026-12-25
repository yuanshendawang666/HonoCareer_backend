"""账号认证路由模块：提供注册、登录、令牌刷新、登出与修改密码接口。"""
from fastapi import APIRouter, Request
from app.api.common import User,ok
from app.api.contracts import R,RegisterDTO,RegisterVO,LoginDTO,RefreshDTO,ChangePasswordDTO,TokensVO
from app.services import auth

router=APIRouter(prefix='/auth',tags=['账号'])

@router.post('/register',response_model=R[RegisterVO])
def register(body:RegisterDTO,request:Request):
    """注册新用户账号。"""
    return ok(request,auth.register(request.app.state.db,request.app.state.settings,body))

@router.post('/login',response_model=R[TokensVO])
def login(body:LoginDTO,request:Request):
    """使用账号密码登录并获取访问令牌与刷新令牌。"""
    return ok(request,auth.login(request.app.state.db,request.app.state.settings,body))

@router.post('/refresh',response_model=R[TokensVO])
def refresh(body:RefreshDTO,request:Request):
    """使用有效刷新令牌原子换取新的访问令牌对。"""
    return ok(request,auth.refresh(request.app.state.db,request.app.state.settings,body.refreshToken))

@router.post('/logout',response_model=R[None])
def logout(request:Request,user:User):
    """退出登录并撤销当前设备的登录会话。"""
    auth.logout(request.app.state.db,user)
    return ok(request)

@router.post('/change-password',response_model=R[None])
def change_password(request:Request,body:ChangePasswordDTO,user:User):
    """修改当前用户密码，成功后撤销该用户在所有设备上的登录会话。"""
    auth.change_password(request.app.state.db,user,body.oldPassword,body.newPassword)
    return ok(request)
