from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from config.config import settings
from routes import admin, public
from utility.db import close_db, init_db
from utility.utils import SECURITY_HEADERS


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield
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
