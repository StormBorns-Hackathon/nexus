import asyncio
import json
from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status

from app.models.database import AsyncSessionLocal
from app.models.workflow_models import Workflow
from app.services.ws_manager import ws_manager
from app.utils.auth_utils import decode_access_token

router = APIRouter()

AUTH_TIMEOUT_SECONDS = 10


async def _authorize(workflow_id: UUID, token: str | None) -> bool:
    if not token:
        return False
    try:
        payload = decode_access_token(token)
    except HTTPException:
        return False
    user_id = payload.get("sub")
    if not user_id:
        return False
    async with AsyncSessionLocal() as db:
        workflow = await db.get(Workflow, workflow_id)
    return workflow is not None and str(workflow.user_id) == str(user_id)


async def _read_token(websocket: WebSocket) -> str | None:
    try:
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS)
        message = json.loads(raw)
    except (asyncio.TimeoutError, ValueError):
        return None
    if not isinstance(message, dict) or message.get("type") != "auth":
        return None
    token = message.get("token")
    return token if isinstance(token, str) else None


@router.websocket("/workflows/{workflow_id}")
async def workflow_ws(websocket: WebSocket, workflow_id: UUID):
    await websocket.accept()
    try:
        token = await _read_token(websocket)
    except WebSocketDisconnect:
        return

    if not await _authorize(workflow_id, token):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    ws_manager.register(workflow_id, websocket)
    try:
        await websocket.send_text(json.dumps({"event": "ready", "workflow_id": str(workflow_id)}))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(workflow_id, websocket)
