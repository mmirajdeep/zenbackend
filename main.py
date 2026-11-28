import asyncio
import os
import urllib.request
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from config.config import settings
from routes import admin, public
from utility.db import close_db, init_db
from utility.utils import SECURITY_HEADERS


# Render's free tier spins the service down after ~15 min with no request, so the next visitor
# pays a slow cold start. Pinging our own public URL (not localhost: it must go through Render's
# edge to count as real traffic) every 2 minutes keeps it awake, even with nobody on the site.
# RENDER_EXTERNAL_URL is set by Render itself; it's absent in local dev, where this just no-ops.
async def keep_awake():
    url = os.environ.get("RENDER_EXTERNAL_URL")
    if not url:
        return
    while True:
        await asyncio.sleep(120)
        try:
            await asyncio.to_thread(urllib.request.urlopen, f"{url}/api/health", timeout=10)
        except Exception as error:
            logger.warning("Self-ping failed: {!r}", error)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    pinger = asyncio.create_task(keep_awake())
    yield
    pinger.cancel()
    await close_db()


app = FastAPI(openapi_url=None, lifespan=lifespan)  # no public API docs

if settings.origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Form-Token", "Authorization"],
    )


@app.middleware("http")
async def protect(request: Request, call_next):
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    return response

app.include_router(public.router)
app.include_router(admin.router)
