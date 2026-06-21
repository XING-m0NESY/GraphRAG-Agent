from __future__ import annotations
from fastapi import Header, HTTPException
from app.config import settings


async def verify_api_key(authorization: str = Header(default="")) -> str:
    if not settings.API_KEY:
        return "anonymous"
    if authorization.startswith("Bearer "):
        token = authorization[7:]
    else:
        token = authorization
    if token != settings.API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API key")
    return token
