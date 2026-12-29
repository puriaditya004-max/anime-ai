from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from anime_ai.ai.character.engine import build_reference_pack
from anime_ai.ai.memory import store as memory_store
from anime_ai.ai.story import StoryBible

router = APIRouter(prefix="/characters", tags=["characters"])


class ReferencePackRequest(BaseModel):
    bible_id: str
    character_name: str


@router.post("/reference-pack")
def create_reference_pack(body: ReferencePackRequest):
    saved = memory_store.get_story_bible(body.bible_id)
    if saved is None:
        raise HTTPException(status_code=404, detail="Story Bible nahi mili.")
    bible = StoryBible.model_validate(saved["story_bible"])
    try:
        pack = build_reference_pack(bible, body.character_name)
        asset = memory_store.save_generated_asset(
            body.bible_id, "character_reference_pack", pack.model_dump()
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Character ya Story Bible nahi mili.")
    return {**asset, "reference_pack": pack.model_dump()}