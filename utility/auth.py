import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

from config.config import settings
from utility.db import get_db

bearer_scheme = HTTPBearer()


class JWTAuth:
    def __init__(self) -> None:
        self.secret_key: str = settings.jwt_secret_key or secrets.token_hex(32)
        self.algorithm: str = settings.jwt_algorithm
        self.expire_minutes: int = settings.jwt_expire_minutes

    def create_access_token(
        self, data: dict[str, Any], expires_delta: timedelta | None = None
    ) -> str:
        to_encode = data.copy()
        to_encode["exp"] = datetime.now(timezone.utc) + (
            expires_delta or timedelta(minutes=self.expire_minutes)
        )
        return jwt.encode(to_encode, self.secret_key, algorithm=self.algorithm)

    def decode_token(self, token: str) -> dict[str, Any] | None:
        try:
            return jwt.decode(
                token,
                self.secret_key,
                algorithms=[self.algorithm],
                options={"require_exp": True},
            )
        except JWTError:
            return None

    # A token carries a fingerprint of the password, so changing the password logs out every old token.
    def fingerprint(self, admin) -> str:
        return hashlib.sha256(admin["password_hash"].encode()).hexdigest()[:16]

    # The admin row when the token is genuine, of this kind, unexpired and for the current password.
    async def verify(self, token: str, kind: str, db):
        payload = self.decode_token(token)
        admin = (
            payload
            and await (
                await db.execute(
                    "SELECT * FROM admin WHERE email = ?", (payload.get("sub"),)
                )
            ).fetchone()
        )
        if (
            admin
            and payload.get("type") == kind
            and payload.get("password_version") == self.fingerprint(admin)
        ):
            return admin
        return None

    # Put on the router that holds every admin endpoint, so none of them can be left open by mistake.
    async def get_current_user(
        self,
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
        db=Depends(get_db),
    ):
        admin = await self.verify(credentials.credentials, "admin", db)
        if admin is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return admin


jwt_auth = JWTAuth()
