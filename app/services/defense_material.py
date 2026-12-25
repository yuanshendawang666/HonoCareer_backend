"""SQLite material lifecycle; ownership, idempotency and immutable session snapshots."""
import hashlib
import json
from pathlib import Path
from app.api.contracts import DefenseContent
from app.services.common import ServiceError, dump, fingerprint, idem_get, idem_put, now, owned, paginate, uid

MIMES={'.pdf':'application/pdf','.docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
       '.pptx':'application/vnd.openxmlformats-officedocument.presentationml.presentation'}

def view(row,detail=False):
    data={'materialId':row['id'],'fileName':row['file_name'],'mimeType':row['mime_type'],
          'status':row['status'],'error':row['error'],'createdAt':row['created_at'],'updatedAt':row['updated_at']}
    if detail: data.update(parsedContent=json.loads(row['parsed_content']))
    return data

def upload(database,settings,user_id,name,content,key):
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
    with database.transaction() as db: return view(owned(db,'defense_materials',identifier,user_id),True)

def listing(database,settings,user_id,limit,cursor):
    rows=[view(r) for r in database.all('SELECT id,file_name,mime_type,status,error,created_at,updated_at FROM defense_materials WHERE user_id=?',(user_id,))]
    return paginate(rows,limit,cursor,f'materials:{user_id}',settings.jwt_secret,('updatedAt','materialId'))

def parse(database,user_id,identifier):
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        if row['job_id'] and row['status']!='failed': return {'jobId':row['job_id'],'status':row['status']}
        job=uid('job')
        db.execute("UPDATE defense_materials SET job_id=?,status='queued',error=NULL,updated_at=? WHERE id=?",(job,now(),identifier))
        return {'jobId':job,'status':'queued'}

def parse_result(database,user_id,identifier):
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        return {'status':row['status'],'jobId':row['job_id'],'error':row['error'],**DefenseContent.model_validate(json.loads(row['parsed_content'])).model_dump()}

def patch(database,user_id,identifier,body):
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        if row['status'] in ('queued','processing'): raise ServiceError(409,'RESOURCE_STATE_CONFLICT','解析中，请稍后编辑')
        content=DefenseContent.model_validate({**json.loads(row['parsed_content']),**body.model_dump(exclude_unset=True)}).model_dump()
        db.execute("UPDATE defense_materials SET parsed_content=?,status='review_required',error=NULL,updated_at=? WHERE id=?",(dump(content),now(),identifier))
        return view(owned(db,'defense_materials',identifier,user_id),True)

def confirm(database,user_id,identifier):
    with database.transaction() as db:
        row=owned(db,'defense_materials',identifier,user_id)
        content=DefenseContent.model_validate(json.loads(row['parsed_content']))
        if row['status'] not in ('review_required','confirmed') or not content.topic:
            raise ServiceError(409,'RESOURCE_STATE_CONFLICT','请先解析并补全材料主题')
        db.execute("UPDATE defense_materials SET status='confirmed',updated_at=? WHERE id=?",(now(),identifier))
        return view(owned(db,'defense_materials',identifier,user_id),True)

def delete(database,user_id,identifier):
    with database.transaction() as db:
        owned(db,'defense_materials',identifier,user_id)
        db.execute('DELETE FROM defense_materials WHERE id=?',(identifier,))
