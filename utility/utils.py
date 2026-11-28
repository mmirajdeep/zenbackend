import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from pathlib import Path

from jose import JWTError, jwt
from fastapi import Request

from config.config import settings

# The one database: contact rate limits, jobs, applications, admin. Defaults to the backend folder
# for local work; hosts that rebuild the app directory on restart (Render, Docker, Heroku) must set
# DB_PATH to a file on a persistent disk, or every restart starts from an empty database.
DB_FILE = Path(settings.db_path) if settings.db_path else Path(__file__).parent.parent / "zen_db.db"
DB_FILE.parent.mkdir(parents=True, exist_ok=True)

# no framing by other sites, no caching, no content-type guessing, HTTPS only.
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}

SECRET = secrets.token_bytes(32)
MAX_CV_BYTES = 5_000_000


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    return (
        salt.hex()
        + ":"
        + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()
    )


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split(":")
    attempt = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1
    ).hex()
    return hmac.compare_digest(attempt, digest)


# A form token is a JWT holding the time it was issued, signed with our secret key so it cannot
# be forged or altered.
def make_token(issued: int = 0) -> str:
    return jwt.encode({"iat": issued or int(time.time())}, SECRET, algorithm="HS256")


# True when the token is really ours, not too fresh (robots submit instantly) and not expired.
def valid_token(token: str) -> bool:
    try:
        issued = jwt.decode(
            token, SECRET, algorithms=["HS256"], options={"require_iat": True}
        )
        # jwt.decode must be given the same secret that jwt.encode used, otherwise it raises an error and the token is refused.
        issued = issued["iat"]
    except JWTError:
        return False
    age = time.time() - issued
    return settings.token_min_seconds <= age <= settings.token_max_minutes * 60


# True when the request comes from a page on our own website (always true while ALLOWED_ORIGINS is empty).
def from_our_site(request: Request) -> bool:
    if not settings.origins:
        return True
    origin = request.headers.get("origin") or ""
    referer = request.headers.get("referer") or ""
    return origin in settings.origins or any(
        referer.startswith(site + "/") for site in settings.origins
    )


# True when this visitor has sent too many messages. Three limits are checked: per IP address,
# per email address typed in the form, and for everyone together. Messages are remembered in the
# shared db (the `hits` table) and forgotten after the window (RATE_WINDOW_MINUTES).
async def rate_limited(
    request: Request, enquiry, db
) -> bool:  # anything with an .email: an Enquiry or an Applicant
    now = time.time()
    window_start = now - settings.rate_window_minutes * 60

    # What we count, and how many of each are allowed.
    limits = {
        "ip:" + request.client.host: settings.rate_limit_per_ip,
        "email:" + enquiry.email.lower(): settings.rate_limit_per_email,
        "everyone": settings.rate_limit_total,
    }

    try:
        # 1. Forget every message older than the window.
        await db.execute("DELETE FROM hits WHERE at < ?", (window_start,))

        # 2. If any limit is already reached, refuse.
        for key, limit in limits.items():
            cursor = await db.execute("SELECT COUNT(*) FROM hits WHERE key = ?", (key,))
            count = (await cursor.fetchone())[0]
            if count >= limit:
                return True

        # 3. Otherwise remember this message and allow it.
        for key in limits:
            await db.execute("INSERT INTO hits (key, at) VALUES (?, ?)", (key, now))
        return False
    except sqlite3.Error:
        return True  # the record cannot be read or written: refuse, rather than allow unlimited messages
