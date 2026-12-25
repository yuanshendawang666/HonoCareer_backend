"""用户画像路由模块：提供四类画像的增删改查、场景推荐匹配及简历一键导入接口。"""
from typing import Literal
from fastapi import APIRouter,Request
from app.api.common import User,Limit,Cursor,Key,ok
from app.api.contracts import R,Page,Scene,ProfileType,Mode,ProfileCreateDTO,ProfilePatchDTO,ProfileVO,ProfileMatchVO,ResumeImportDTO
from app.services.common import ServiceError
from app.services import profile
router=APIRouter(prefix='/profiles',tags=['面试画像'])

@router.get('',response_model=R[Page[ProfileVO]])
def listing(request:Request,user:User,type:ProfileType|None=None,limit:Limit=20,cursor:Cursor=None):
    """分页列出当前用户的画像（可按画像类型筛选）。"""
    return ok(request,profile.listing(request.app.state.db,request.app.state.settings,user['id'],type,limit,cursor))

@router.get('/matches',response_model=R[Page[ProfileMatchVO]])
def matches(request:Request,user:User,scene:Scene,mode:Mode='interview',limit:Limit=20,cursor:Cursor=None):
    """校验模式与场景一致后，返回适配当前训练场景的候选画像列表。"""
    if (mode == 'defense') != (scene in ('thesis','research','course')):
        raise ServiceError(400,'VALIDATION_ERROR','模式与场景不匹配')
    return ok(request,profile.matches(request.app.state.db,request.app.state.settings,user['id'],scene,limit,cursor))

@router.post('',response_model=R[ProfileVO])
def create(body:ProfileCreateDTO,request:Request,user:User,idempotency_key:Key):
    """幂等创建新的用户训练画像。"""
    return ok(request,profile.create(request.app.state.db,user['id'],body,idempotency_key))

@router.get('/{profile_id}',response_model=R[ProfileVO])
def get(profile_id:str,request:Request,user:User):
    """获取指定画像的完整信息。"""
    return ok(request,profile.get(request.app.state.db,user['id'],profile_id))

@router.patch('/{profile_id}',response_model=R[ProfileVO])
def patch(profile_id:str,body:ProfilePatchDTO,request:Request,user:User):
    """带乐观锁版本号增量更新画像内容。"""
    return ok(request,profile.patch(request.app.state.db,user['id'],profile_id,body))

@router.delete('/{profile_id}',response_model=R[None])
def delete(profile_id:str,request:Request,user:User):
    """删除指定画像。"""
    profile.delete(request.app.state.db,user['id'],profile_id)
    return ok(request)

@router.post('/{profile_id}/resume-import',response_model=R[ProfileVO])
def import_resume(profile_id:str,body:ResumeImportDTO,request:Request,user:User):
    """将已确认简历中的选定字段导入至求职画像。"""
    return ok(request,profile.import_resume(request.app.state.db,user['id'],profile_id,body))
