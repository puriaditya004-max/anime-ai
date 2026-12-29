from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from anime_ai.core.security import create_access_token, get_current_user_id
from anime_ai.services.identity import authenticate_user, register_user

router = APIRouter(prefix="/auth", tags=["auth"])


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=10, max_length=256)


@router.post("/register")
def create_account(body: Credentials):
    try:
        user = register_user(body.username, body.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {**user, "access_token": create_access_token(user["user_id"]), "token_type": "bearer"}


@router.post("/login")
def login(body: Credentials):
    user = authenticate_user(body.username, body.password)
    if user is None:
        raise HTTPException(status_code=401, detail="Username or password was not accepted.")
    return {**user, "access_token": create_access_token(user["user_id"]), "token_type": "bearer"}


@router.get("/me")
async def me(user_id: str = Depends(get_current_user_id)):
    return {"user_id": user_id}
