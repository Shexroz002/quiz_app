from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.duel.live import duel_hub
from app.websocket.utils import authenticate_websocket

duel_ws_router = APIRouter()


@duel_ws_router.websocket("/ws/duel")
async def duel_websocket(websocket: WebSocket):
    """Bellashuv: queue, play and finish over one socket.

    Client -> server ``{"event": ..., "data": {...}}``:
    ``queue:join {subject}``, ``queue:leave``, ``duel:answer {duel_id, position, option}``,
    ``duel:react {duel_id, kind}``, ``ping``.
    """
    user = await authenticate_websocket(websocket)
    if not user:
        return
    await websocket.accept()
    user_id = user.id
    await duel_hub.connect(user_id, websocket)
    try:
        while True:
            frame = await websocket.receive_json()
            if not isinstance(frame, dict):
                continue
            event = frame.get("event")
            data = frame.get("data") if isinstance(frame.get("data"), dict) else {}
            if event == "queue:join":
                await duel_hub.join_queue(user_id, str(data.get("subject") or ""))
            elif event == "queue:leave":
                await duel_hub.leave_queue(user_id)
            elif event == "duel:answer":
                try:
                    duel_id, position = int(data.get("duel_id")), int(data.get("position"))
                except (TypeError, ValueError):
                    await duel_hub.error(user_id, "bad_request", "duel_id va position kerak.")
                    continue
                await duel_hub.answer(user_id, duel_id, position, str(data.get("option") or ""))
            elif event == "duel:react":
                try:
                    duel_id = int(data.get("duel_id"))
                except (TypeError, ValueError):
                    continue
                await duel_hub.react(user_id, duel_id, str(data.get("kind") or ""))
            elif event in ("ping", "heartbeat"):
                await duel_hub.send(user_id, "pong")
            else:
                await duel_hub.error(user_id, "unknown_event", "Noma’lum hodisa.")
    except WebSocketDisconnect:
        pass
    except Exception:
        try:
            await websocket.close()
        except Exception:
            pass
    finally:
        await duel_hub.disconnect(user_id, websocket)
