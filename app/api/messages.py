"""会话消息与 SSE 事件流路由模块：处理用户回答提交、历史消息查询及支持断点续传的流式事件推送。"""
import asyncio
import time
from typing import Annotated
from fastapi import APIRouter,Header,Request
from fastapi.responses import StreamingResponse
from app.api.common import User,Limit,Cursor,ok
from app.api.contracts import R,Page,MessageCreateDTO,MessageVO,MessageAcceptedVO
from app.services import message
from app.services.common import dump
router=APIRouter(prefix='/sessions',tags=['面试消息与 SSE'])

@router.post('/{session_id}/messages',response_model=R[MessageAcceptedVO])
def submit(session_id:str,body:MessageCreateDTO,request:Request,user:User):
    """提交本轮用户回答并将 AI 回复任务入队，立即返回 responseId。"""
    return ok(request,message.submit(request.app.state.db,user['id'],session_id,body))

@router.get('/{session_id}/messages',response_model=R[Page[MessageVO]])
def listing(session_id:str,request:Request,user:User,limit:Limit=20,cursor:Cursor=None):
    """分页查询会话历史消息记录。"""
    return ok(request,message.listing(request.app.state.db,request.app.state.settings,user['id'],session_id,limit,cursor))

@router.get('/{session_id}/responses/{response_id}/events',response_class=StreamingResponse,
            responses={200:{'description':'SSE journal; event discriminates each JSON data envelope.','content':{'text/event-stream':{'schema':{'type':'string'}}}}})
async def events(session_id:str,response_id:str,request:Request,user:User,last_event_id:Annotated[str|None,Header(alias='Last-Event-ID',max_length=120)]=None):
    """订阅指定回复的持久化 SSE 事件流，支持携带 Last-Event-ID 从断线位置续传且不重复请求模型。"""
    database=request.app.state.db
    last_seq=message.validate_stream(database,user['id'],session_id,response_id,last_event_id)
    async def stream():
        """按 40ms 轮询 events 表持续输出新事件与 15 秒保活心跳，直到回复进入终态或客户端断开。"""
        nonlocal last_seq
        heartbeat=time.monotonic()
        while not await request.is_disconnected():
            # Read the journal and terminal state in one snapshot, so a concurrent
            # completion cannot make us close before emitting its final events.
            with database.transaction() as db:
                rows=[dict(row) for row in db.execute('SELECT * FROM events WHERE response_id=? AND seq>? ORDER BY seq',(response_id,last_seq))]
                current=db.execute('SELECT status FROM responses WHERE id=?',(response_id,)).fetchone()
            for row in rows:
                last_seq=row['seq']
                yield f"id: {row['id']}\nevent: {row['event']}\ndata: {dump(message.event_view(row))}\n\n"
            if not current or current['status'] in ('completed','failed','cancelled'): break
            if time.monotonic()-heartbeat>15:
                yield ': heartbeat\n\n'; heartbeat=time.monotonic()
            await asyncio.sleep(0.04)
    return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-cache, no-store','X-Accel-Buffering':'no'})
