from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from anime_ai.ai.router import LLMError, get_llm
from anime_ai.core.security import get_current_user_id

router = APIRouter(prefix="/llm", tags=["llm"])


class PingRequest(BaseModel):
    prompt: str = "Explain what an anime is in one line."


@router.post("/ping")
def ping(body: PingRequest, user_id: str = Depends(get_current_user_id)):
    try:
        llm = get_llm()
        text = llm.generate_text(body.prompt, temperature=0.3)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return {"provider": llm.name, "model": llm.model, "response": text, "user_id": user_id}
