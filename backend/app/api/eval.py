"""The two endpoints the automated tests use. Added only when ENABLE_EVAL_HOOKS=true."""

import uuid

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from app.agent.chats import ChatNotFound, ShipmentNotFound
from app.tms.errors import AuthError, NotFoundError, TmsError

router = APIRouter(prefix="/api/eval")


class Start(BaseModel):
    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: SecretStr = Field(min_length=1)  # SecretStr never prints its value


class Incoming(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _messages(texts: list[str]) -> list[dict]:
    return [{"text": text} for text in texts]


@router.post("/conversations")
async def start(body: Start, request: Request) -> dict:
    try:
        chat_id, texts = await request.app.state.chats.start(
            body.awb, body.tms_api_key.get_secret_value())
    except AuthError:
        raise HTTPException(401, "the TMS refused this API key") from None
    except (ShipmentNotFound, NotFoundError):
        raise HTTPException(404, "shipment not found") from None
    except TmsError:
        raise HTTPException(503, "the TMS is not answering, try again") from None
    return {"conversation_id": str(chat_id), "messages": _messages(texts)}


@router.post("/conversations/{conversation_id}/messages")
async def message(conversation_id: str, body: Incoming, request: Request) -> dict:
    try:
        texts = await request.app.state.chats.message(uuid.UUID(conversation_id), body.text)
    except (ValueError, ChatNotFound):
        raise HTTPException(404, "conversation not found") from None
    return {"messages": _messages(texts)}
