"""答辩材料全生命周期服务：处理文件校验上传、异步解析入队、人工校对编辑、确认与删除。"""
import hashlib
import json
from pathlib import Path
from app.api.contracts import DefenseContent
from app.services.common import ServiceError, dump, fingerprint, idem_get, idem_put, now, owned, paginate, uid

# 允许上传的答辩材料后缀与对应 MIME 类型映射
MIMES={'.pdf':'application/pdf','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
       '.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation'}

def view(row,detail=False):
    """将数据库答辩材料行转换为接口响应视图字典，detail=True 时附带解析内容与错误信息。"""
    data={'materialId':row['id'],'fileName':row['file_name'],'mimeType':row['mime_type'],
          'status':row['status'],'error':row['error'],'createdAt':row['created_at'],'updatedAt':row['updated_at']}
    if detail: data.update(parsedContent=json.loads(row['parsed_content']))
    return data

def upload(database,settings,user_id,name,content,key):
    """校验答辩材料扩展名、魔数头与大小后幂等入库，初始状态为 uploaded。"""
    name=Path(name.replace('\\','/')).name
    suffix=Path(name).suffix.lower()
    if suffix not in MIMES: raise ServiceError(415,'UNSUPPORTED_FILE_TYPE','答辩材料仅支持 PDF、DOCX、PPTX')
    if not content or len(content)>settings.max_file_bytes: raise ServiceError(413,'FILE_TOO_LARGE','文件为空或超过大小限制')
    if not content.startswith(b'%PDF-' if suffix=='.pdf' else b'PK'):
        raise ServiceError(415,'UNSUPPORTED_FILE_TYPE','文件格式与扩展名不一致')
    digest=fingerprint({'fileName':name,'sha256':hashlib.sha256(content).hexdigest()})
    with database.transaction() as db:
        identifier=idem_get(db,user_id,'defense_materials',key,digest)
        if identifier: return view(owned(db,'defense_materials',identifier,user_id))
        identifier,stamp=uid('mat'),now()
        db.execute('INSERT INTO defense_materials (id,user_id,file_name,mime_type,file_data,status,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',
                   (identifier,user_id,name,MIMES[suffix],content,'uploaded',stamp,stamp))
        idem_put(db,user_id,'defense_materials',key,digest,identifier)
        return view(owned(db,'defense_materials',identifier,user_id))

def get(database,user_id,identifier):
    """查询单份答辩材料详情（含结构化解析内容）。"""
    with database.transaction() as db: return view(owned(db,'defense_materials',identifier,user_id),True)

def listing(database,settings,user_id,limit,cursor):
    rows=[view(r) for r in database.all('SELECT id,file_name,mime_type,status,error,created_at,updated_at FROM defense_materials WHERE user_id=?',(user_id,))]
    return paginate(rows,limit,cursor,f'materials:{user_id}',settings.jwt_secret,('updatedAt','materialId'))

def parse(database,user_id,identifier):
    """将答辩材料标记为 queued 触发后台异步解析，已有非失败任务时直接幂等返回。"""
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        if row['job_id'] and row['status']!='failed': return {'jobId':row['job_id'],'status':row['status']}
        job=uid('job')
        db.execute("UPDATE defense_materials SET job_id=?,status='queued',error=NULL,updated_at=? WHERE id=?",(job,now(),identifier))
        return {'jobId':job,'status':'queued'}

def parse_result(database,user_id,identifier):
    """查询答辩材料的解析状态及符合 DefenseContent 结构的抽取字段。"""
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        return {'status':row['status'],'jobId':row['job_id'],'error':row['error'],**DefenseContent.model_validate(json.loads(row['parsed_content'])).model_dump()}

def patch(database,user_id,identifier,body):
    """在非解析中状态下合并更新答辩材料的解析结果，便于用户手动校对修正。"""
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        if row['status'] in ('queued','processing'): raise ServiceError(409,'RESOURCE_STATE_CONFLICT','解析中，请稍后编辑')
        content=DefenseContent.model_validate({**json.loads(row['parsed_content']),**body.model_dump(exclude_unset=True)}).model_dump()
        db.execute("UPDATE defense_materials SET parsed_content=?,status='review_required',error=NULL,updated_at=? WHERE id=?",(dump(content),now(),identifier))
        return view(owned(db,'defense_materials',identifier,user_id),True)

def confirm(database,user_id,identifier):
    """校验材料已具备课题主题后将其状态确认为 confirmed，供答辩会话快照引用。"""
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        content=DefenseContent.model_validate(json.loads(row['parsed_content']))
        if row['status'] not in ('review_required','confirmed') or not content.topic:
            raise ServiceError(409,'RESOURCE_STATE_CONFLICT','请先解析并补全材料主题')
        db.execute("UPDATE defense_materials SET status='confirmed',updated_at=? WHERE id=?",(now(),identifier))
        return view(owned(db,'defense_materials',identifier,user_id),True)

def delete(database,user_id,identifier):
    """删除用户拥有的答辩材料原记录（不影响已创建历史会话中保存的快照）。"""
    with database.transaction() as db:
        owned(db,'defense_materials',identifier,user_id)
        db.execute('DELETE FROM defense_materials WHERE id=?',(identifier,))
