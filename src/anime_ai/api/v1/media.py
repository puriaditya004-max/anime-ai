from datetime import datetime, timezone

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import Response

from anime_ai.ai.memory.assets import read_media_asset
from anime_ai.ai.memory import store
from anime_ai.core.config import settings
from anime_ai.core.security import assert_asset_access, sign_asset, verify_access_token, verify_asset_signature

router = APIRouter(prefix="/media", tags=["media"])


@router.post("/{asset_id}/signed-url")
def create_signed_url(asset_id: str, authorization: str | None = Header(default=None)):
    if settings.auth_required and not authorization:
        raise HTTPException(status_code=401, detail="Bearer access token required.")
    user_id = "local"
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.casefold() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Use a Bearer access token.")
        user_id = verify_access_token(token)
    asset = assert_asset_access(asset_id, user_id)
    if not asset["content"].get("file_path"):
        raise HTTPException(status_code=404, detail="Media file not found.")
    expires = int(datetime.now(timezone.utc).timestamp()) + 600
    signature = sign_asset(asset_id, expires)
    return {"asset_id": asset_id, "expires_at": expires, "url": f"/api/v1/media/{asset_id}?expires_at={expires}&signature={signature}"}


@router.post("/{asset_id}/approve")
def approve_media_asset(asset_id: str, authorization: str | None = Header(default=None)):
    if settings.auth_required and not authorization:
        raise HTTPException(status_code=401, detail="Bearer access token required.")
    user_id = "local"
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.casefold() != "bearer" or not token:
            raise HTTPException(status_code=401, detail="Use a Bearer access token.")
        user_id = verify_access_token(token)
    asset = assert_asset_access(asset_id, user_id)
    if asset["asset_type"] not in {"shot_image", "shot_video"}:
        raise HTTPException(status_code=400, detail="Only generated shot images and videos can be approved.")
    content = dict(asset["content"])
    content.update({
        "needs_review": False,
        "review_status": "approved",
        "approved_at": datetime.now(timezone.utc).isoformat(),
    })
    updated = store.update_generated_asset_content(asset_id, content)
    if updated is None:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    return {"asset_id": asset_id, "asset_type": asset["asset_type"], "review_status": "approved"}


@router.get("/{asset_id}")
def download_media(
    asset_id: str,
    expires_at: int | None = Query(None),
    signature: str | None = Query(None),
    authorization: str | None = Header(default=None),
):
    if expires_at is not None or signature is not None:
        if expires_at is None or not signature or not verify_asset_signature(asset_id, expires_at, signature):
            raise HTTPException(status_code=403, detail="Signed media URL is invalid or expired.")
        asset = store.get_generated_asset(asset_id)
        if asset is None:
            raise HTTPException(status_code=404, detail="Media asset not found.")
    else:
        if settings.auth_required and not authorization:
            raise HTTPException(status_code=401, detail="Bearer access token or signed URL required.")
        user_id = "local"
        if authorization:
            scheme, _, token = authorization.partition(" ")
            if scheme.casefold() != "bearer" or not token:
                raise HTTPException(status_code=401, detail="Use a Bearer access token.")
            user_id = verify_access_token(token)
        asset = assert_asset_access(asset_id, user_id)
    try:
        asset, data = read_media_asset(asset_id)
    except (KeyError, FileNotFoundError, ValueError):
        raise HTTPException(status_code=404, detail="Media file not found.") from None
    mime = asset["content"].get("mime_type", "application/octet-stream")
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'inline; filename="{asset_id}"', "Cache-Control": "private, max-age=300"},
    )
