"""Java 백엔드(로그인/회원가입)가 발급한 토큰을 검증하는 FastAPI 의존성.

Python 서비스는 자체 로그인이 없다. 요청에 실려온 Authorization 헤더를
그대로 Java 의 GET /api/auth/validate 로 넘겨서 userId 를 받아온다.
"""
from __future__ import annotations

import httpx
from fastapi import Header, HTTPException

from specpilot.config import JAVA_AUTH_URL


async def get_current_user_id(authorization: str | None = Header(default=None)) -> int:
    if not authorization:
        raise HTTPException(401, "인증 토큰이 없습니다")

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                f"{JAVA_AUTH_URL}/api/auth/validate",
                headers={"Authorization": authorization},
            )
    except httpx.HTTPError as error:
        raise HTTPException(503, f"인증 서버에 연결할 수 없습니다: {error}") from error

    if response.status_code != 200:
        raise HTTPException(401, "유효하지 않은 토큰입니다")

    return response.json()["userId"]
