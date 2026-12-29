from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from anime_ai.ai.router import LLMError, get_llm

router = APIRouter(prefix="/llm", tags=["llm"])


class PingRequest(BaseModel):
    prompt: str = "Ek line me batao: anime kya hota hai?"


@router.post("/ping")
def ping(body: PingRequest):
    """LLM connection test: key aur model sahi hai ya nahi."""
    try:
        llm = get_llm()
        text = llm.generate_text(body.prompt, temperature=0.3)
    except LLMError as e:
        raise HTTPException(status_code=502, detail=str(e))
    return {"provider": llm.name, "model": llm.model, "response": text}