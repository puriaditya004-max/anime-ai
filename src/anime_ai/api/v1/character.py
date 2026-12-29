from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from anime_ai.ai.character.engine import build_reference_pack
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.story import StoryBible
from anime_ai.core.security import assert_bible_access, get_current_user_id

router = APIRouter(prefix="/characters", tags=["characters"])


class ReferencePackRequest(BaseModel):
    bible_id: str
    character_name: str


@router.post("/reference-pack")
def create_reference_pack(body: ReferencePackRequest, user_id: str = Depends(get_current_user_id)):
    saved = assert_bible_access(body.bible_id, user_id)
    bible = StoryBible.model_validate(saved["story_bible"])
    try:
        pack = build_reference_pack(bible, body.character_name)
    except KeyError:
        raise HTTPException(status_code=404, detail="Character not found.") from None
    asset = memory_store.save_generated_asset(body.bible_id, "character_reference_pack", pack.model_dump())
    return {**asset, "reference_pack": pack.model_dump()}
