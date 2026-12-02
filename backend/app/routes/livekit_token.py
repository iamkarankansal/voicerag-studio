import json
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException
from livekit import api
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..schemas import TokenIn, TokenOut
from .kbs import get_kb_or_404

router = APIRouter(prefix="/api/livekit", tags=["livekit"])
log = logging.getLogger(__name__)


@router.post("/token", response_model=TokenOut)
async def create_token(body: TokenIn, db: Session = Depends(get_db)):
    s = get_settings()
    if not (s.livekit_url and s.livekit_api_key and s.livekit_api_secret):
        raise HTTPException(503, "LiveKit is not configured (LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET)")
    kb = get_kb_or_404(db, body.kb_id)

    room = f"kb-{kb.id[:8]}-{uuid.uuid4().hex[:6]}"
    meta = json.dumps({"kb_id": kb.id, "model": body.model})

    # Create the room up-front (metadata = kb_id, model) and explicitly dispatch the agent to it.
    # Note: a token's RoomConfiguration only applies when the join *creates* the room, so once
    # we pre-create it, the explicit dispatch below is what actually brings the agent in.
    try:
        async with api.LiveKitAPI(s.livekit_url, s.livekit_api_key, s.livekit_api_secret) as lk:
            await lk.room.create_room(api.CreateRoomRequest(name=room, metadata=meta, empty_timeout=120))
            await lk.agent_dispatch.create_dispatch(
                api.CreateAgentDispatchRequest(agent_name=s.livekit_agent_name, room=room, metadata=meta)
            )
    except Exception as e:  # if this fails the room doesn't exist yet, so the token config dispatches
        log.warning("create_room/dispatch failed (falling back to token dispatch): %s", e)

    token = (
        api.AccessToken(s.livekit_api_key, s.livekit_api_secret)
        .with_identity(f"user-{uuid.uuid4().hex[:8]}")
        .with_name(body.participant_name)
        .with_metadata(meta)
        .with_grants(
            api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True, can_publish_data=True)
        )
        .with_room_config(
            api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=s.livekit_agent_name, metadata=meta)])
        )
        .to_jwt()
    )
    return TokenOut(token=token, url=s.livekit_url, room=room)
