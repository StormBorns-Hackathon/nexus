from uuid import UUID

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status

from app.models.database import AsyncSessionLocal
from app.models.workflow_models import Workflow
from app.services.ws_manager import ws_manager
from app.utils.auth_utils import decode_access_token

router = APIRouter()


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


@router.websocket("/workflows/{workflow_id}")
async def workflow_ws(websocket: WebSocket, workflow_id: UUID):
    if not await _authorize(workflow_id, websocket.query_params.get("token")):
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    await ws_manager.connect(workflow_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        ws_manager.disconnect(workflow_id, websocket)
