from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limit import limiter
from app.services.ai_assistant_service import AIAssistantService

router = APIRouter(tags=["assistant"])


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)


@router.post("/assistant/chat")
@limiter.limit("10/minute")
async def chat(request: Request, body: ChatRequest, db: Session = Depends(get_db)):
    """Answer a question grounded in current platform data. Not an official emergency service."""
    return await AIAssistantService(db).answer(body.query)
