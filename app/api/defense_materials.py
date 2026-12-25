"""答辩材料路由模块：提供 PDF/DOCX/PPTX 上传、下载、异步解析、校对编辑、确认与删除接口。"""
from typing import Annotated
from fastapi import APIRouter,Request,UploadFile,File,Response
from urllib.parse import quote
from app.api.common import User,Limit,Cursor,Key,ok
from app.api.contracts import R,Page,DefenseMaterialVO,DefenseParseVO,ParseJobVO,DefensePatchDTO
from app.services import defense_material as material
from app.services.common import owned

router=APIRouter(prefix='/defense-materials',tags=['答辩材料'])

@router.post('',response_model=R[DefenseMaterialVO])
async def upload(request:Request,user:User,idempotency_key:Key,file:Annotated[UploadFile,File()]):
    """幂等上传答辩材料文件并保存至数据库。"""
    content=await file.read(request.app.state.settings.max_file_bytes+1)
    await file.close()
    return ok(request,material.upload(request.app.state.db,request.app.state.settings,user['id'],file.filename or 'material',content,idempotency_key))

@router.get('',response_model=R[Page[DefenseMaterialVO]])
def listing(request:Request,user:User,limit:Limit=20,cursor:Cursor=None):
    """分页列出当前用户的答辩材料。"""
    return ok(request,material.listing(request.app.state.db,request.app.state.settings,user['id'],limit,cursor))

@router.get('/{material_id}',response_model=R[DefenseMaterialVO])
def get(material_id:str,request:Request,user:User):
    """获取指定答辩材料的详情及解析结果。"""
    return ok(request,material.get(request.app.state.db,user['id'],material_id))

@router.post('/{material_id}/parse',response_model=R[ParseJobVO])
def parse(material_id:str,request:Request,user:User):
    """提交答辩材料异步解析任务并返回任务状态。"""
    return ok(request,material.parse(request.app.state.db,user['id'],material_id))

@router.get('/{material_id}/file',response_class=Response)
def download(material_id:str,request:Request,user:User):
    """以附件形式安全下载用户自己的答辩材料原文件。"""
    with request.app.state.db.transaction() as db:
        row=owned(db,'defense_materials',material_id,user['id'])
    return Response(row['file_data'],media_type=row['mime_type'],headers={
        'Content-Disposition':"attachment; filename*=UTF-8''"+quote(row['file_name']),
        'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})

@router.get('/{material_id}/parse',response_model=R[DefenseParseVO])
def parse_result(material_id:str,request:Request,user:User):
    """查询答辩材料异步解析进度及结构化内容。"""
    return ok(request,material.parse_result(request.app.state.db,user['id'],material_id))

@router.patch('/{material_id}/parsed-content',response_model=R[DefenseMaterialVO])
def patch(material_id:str,body:DefensePatchDTO,request:Request,user:User):
    """手动修改校对答辩材料的结构化解析内容。"""
    return ok(request,material.patch(request.app.state.db,user['id'],material_id,body))

@router.post('/{material_id}/confirm',response_model=R[DefenseMaterialVO])
def confirm(material_id:str,request:Request,user:User):
    """确认答辩材料内容，使其可用于创建模拟答辩会话。"""
    return ok(request,material.confirm(request.app.state.db,user['id'],material_id))

@router.delete('/{material_id}',response_model=R[None])
def delete(material_id:str,request:Request,user:User):
    """删除指定答辩材料。"""
    material.delete(request.app.state.db,user['id'],material_id)
    return ok(request)
