"""Real-time chat. Protocol (JSON text frames):
  client -> {"type":"auth","token":<access JWT>}                 (first frame, web)
         or {"type":"auth","device_id":...,"device_secret":...}  (first frame, mobile: no tokens)
  client -> {"type":"message","text":..., "client_msg_id":...}
  client -> {"type":"end"}
  server -> {"type":"ready", seconds_left, ...} | ack | meta | delta | low_balance | turn_done | tick | ended | error
The `tick` events carry the SERVER's remaining time; the client timer is display-only.
"""
import asyncio
import uuid

import jwt
from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, WebSocketException
from fastapi.concurrency import iterate_in_threadpool, run_in_threadpool

from app.core.config import get_settings
from app.core.database import get_db, get_session_factory
from app.core.security import decode_access_token
from app.models import User
from app.services.ai.factory import get_llm, try_get_embedder
from app.services.consultation import billing, chat

router = APIRouter(tags=["chat"])


def _state(s: billing.Snapshot) -> dict:
    return {"seconds_left": s.seconds_left, "charged_paise": s.charged_paise, "balance_paise": s.balance_paise,
            "free_seconds": s.free_seconds, "tokens": s.tokens}


def require_allowed_origin(ws: WebSocket) -> None:
    """Browsers always send Origin on WebSocket handshakes: refuse other sites (defence in depth; auth is
    first-frame token, not cookies). Runs first so nothing else is resolved for a rejected handshake."""
    origin = ws.headers.get("origin")
    if origin and origin not in get_settings().cors_origin_list:
        raise WebSocketException(code=4403)


@router.websocket("/chat/ws/{consultation_id}", dependencies=[Depends(require_allowed_origin)])
async def chat_ws(ws: WebSocket, consultation_id: uuid.UUID, db=Depends(get_db), factory=Depends(get_session_factory),
                  llm=Depends(get_llm)):
    await ws.accept()
    send_lock = asyncio.Lock()

    async def send(obj):
        async with send_lock:
            try:
                await ws.send_json(obj, mode="text")
            except (WebSocketDisconnect, RuntimeError):
                pass  # socket already closed (e.g. the ticker closed it after the consultation ended)

    # --- authenticate with the first frame (keeps tokens out of URLs and logs)
    try:
        first = await asyncio.wait_for(ws.receive_json(), timeout=10)
        if first.get("type") != "auth":
            raise ValueError
        if first.get("device_id"):  # mobile: {"type":"auth","device_id":...,"device_secret":...}
            from app.services.auth.service import user_from_device
            user = await run_in_threadpool(user_from_device, db, first.get("device_id"), first.get("device_secret"))
        else:                       # web: {"type":"auth","token":<access JWT>}
            user_id = uuid.UUID(decode_access_token(first["token"])["sub"])
            user = await run_in_threadpool(db.get, User, user_id)
        if not user or not user.is_active:
            raise ValueError
        await run_in_threadpool(chat.owned, db, user.id, consultation_id)
    except (ValueError, KeyError, jwt.PyJWTError, asyncio.TimeoutError, HTTPException, WebSocketDisconnect, TypeError):
        await ws.close(code=4401)
        return
    embedder = try_get_embedder()

    def tick_sync():
        with factory() as s:
            c, snap = billing.refresh_state(s, consultation_id)
            return c.status, c.end_reason, snap

    async def ticker():
        while True:
            await asyncio.sleep(get_settings().tick_seconds)
            status, reason, snap = await run_in_threadpool(tick_sync)
            await send({"type": "tick", **_state(snap)})
            if snap.low_balance:
                await send({"type": "low_balance", "seconds_left": snap.seconds_left})
            if status == "ended":
                await send({"type": "ended", "reason": reason, **_state(snap)})
                await ws.close()
                return

    c, snap = await run_in_threadpool(billing.refresh_state, db, consultation_id)
    await send({"type": "ready", "status": c.status, **_state(snap)})
    tick_task = asyncio.create_task(ticker())
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "message":
                try:
                    gen = chat.run_turn(db, llm, embedder, user.id, consultation_id, str(msg.get("text", "")),
                                        msg.get("client_msg_id"))
                    async for ev in iterate_in_threadpool(gen):
                        await send(ev)
                except HTTPException as e:
                    await send({"type": "error", "status": e.status_code, "message": e.detail})
            elif msg.get("type") == "end":
                c = await run_in_threadpool(chat.end_consultation, db, llm, user.id, consultation_id, "user")
                await send({"type": "ended", "reason": c.end_reason, **_state(billing._snapshot(db, c))})
                await ws.close()
                return
    except WebSocketDisconnect:
        pass  # billing continues server-side until the idle timeout or the sweeper ends the consultation
    finally:
        tick_task.cancel()
