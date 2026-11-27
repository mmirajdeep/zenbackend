import secrets
import sqlite3
import time
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Request,
    UploadFile,
)
from loguru import logger
from config.config import settings
from config.models import (
    Applicant,
    CodeRequest,
    ContactResponse,
    Enquiry,
    HealthResponse,
    TokenResponse,
)
from utility.db import get_db
from utility.mail import send_application, send_code, send_email
from utility.utils import (
    MAX_CV_BYTES,
    from_our_site,
    make_token,
    rate_limited,
    valid_token,
)

router = APIRouter(prefix="/api")


@router.get("/health", response_model=HealthResponse)
def health():
    return HealthResponse(email_configured=settings.email_ready)


# Step 1: the contact page asks for a signed, short-lived token.
@router.get("/token", response_model=TokenResponse)
def token(request: Request):
    if not from_our_site(request):
        logger.warning("Token refused: not from our website ({})", request.client.host)
        raise HTTPException(403, "This form can only be used from our website.")
    return TokenResponse(token=make_token())


# Step 2: the form. Allowed only from our website, with a valid token, within the rate limits.
@router.post("/contact", response_model=ContactResponse)
async def contact(
    enquiry: Enquiry,
    request: Request,
    x_form_token: str = Header(default=""),
    db=Depends(get_db),
):
    ip = request.client.host

    if not from_our_site(request):
        refusal = (403, "This form can only be used from our website.")
    elif not valid_token(x_form_token):
        refusal = (401, "Your session expired. Please reload the page and try again.")
    elif (
        enquiry.website
    ):  # spam robot filled the hidden field: pretend it worked, send nothing
        logger.warning("Spam trap triggered ({})", ip)
        return ContactResponse()
    elif not settings.email_ready:
        refusal = (503, "Email is not set up on the server yet.")
    elif await rate_limited(request, enquiry, db):
        refusal = (429, "Too many messages. Please try again in a few minutes.")
    else:
        refusal = None

    if refusal:
        logger.warning("Form refused ({}): {} ({})", *refusal, ip)
        raise HTTPException(*refusal)

    try:
        await send_email(enquiry)
    except Exception as error:
        logger.error("Could not send enquiry email: {!r}", error)
        raise HTTPException(
            502, "We could not send your message. Please email us directly."
        )
    logger.info("Enquiry emailed ({})", ip)
    return ContactResponse()


@router.get("/careers")
async def open_jobs(db=Depends(get_db)):
    cursor = await db.execute(
        "SELECT id, title, location, type, description, created_at FROM jobs WHERE open = 1 ORDER BY id DESC"
    )
    return [dict(row) for row in await cursor.fetchall()]


# Step 1 of applying: email a 6-digit code to the applicant. Same site/token/rate-limit checks as the contact form.
@router.post("/careers/{job_id}/code")
async def send_apply_code(
    job_id: int,
    body: CodeRequest,
    request: Request,
    x_form_token: str = Header(default=""),
    db=Depends(get_db),
):
    if not from_our_site(request):
        raise HTTPException(403, "This form can only be used from our website.")
    if not valid_token(x_form_token):
        raise HTTPException(
            401, "Your session expired. Please reload the page and try again."
        )
    email = body.email.lower()
    # job 0 is the general application (no particular job)
    if (
        job_id
        and not await (
            await db.execute("SELECT 1 FROM jobs WHERE id = ? AND open = 1", (job_id,))
        ).fetchone()
    ):
        raise HTTPException(404, "This job is no longer open.")
    if await (
        await db.execute(
            "SELECT 1 FROM applications WHERE COALESCE(job_id, 0) = ? AND email = ?",
            (job_id, email),
        )
    ).fetchone():
        raise HTTPException(
            409, "You have already applied for this job with this email."
        )
    if await rate_limited(request, body, db):
        raise HTTPException(
            429, "Too many requests. Please try again in a few minutes."
        )
    code = f"{secrets.randbelow(10**6):06d}"
    await db.execute(
        "INSERT OR REPLACE INTO codes (email, code, expires, tries) VALUES (?, ?, ?, 0)",
        (email, code, time.time() + 600),
    )
    try:
        await send_code(email, code)
    except Exception as error:
        logger.error("Could not send verification code: {!r}", error)
        raise HTTPException(
            502,
            "We could not send the code. Please check the email address and try again.",
        )
    return {"ok": True}


# Step 2: the application. Needs the emailed code; one application per email per job.
@router.post("/careers/{job_id}/apply")
async def apply(
    job_id: int,
    applicant: Annotated[Applicant, Form()],
    request: Request,
    background_tasks: BackgroundTasks,
    cv: UploadFile = File(),
    x_form_token: str = Header(default=""),
    db=Depends(get_db),
):
    if not from_our_site(request):
        raise HTTPException(403, "This form can only be used from our website.")
    if not valid_token(x_form_token):
        raise HTTPException(
            401, "Your session expired. Please reload the page and try again."
        )
    if applicant.website:  # spam robot filled the hidden field: pretend it worked
        return {"ok": True}
    email = applicant.email.lower()
    if job_id:
        job = await (
            await db.execute(
                "SELECT title FROM jobs WHERE id = ? AND open = 1", (job_id,)
            )
        ).fetchone()
    else:
        job = {"title": "General application"}
    if not job:
        raise HTTPException(404, "This job is no longer open.")
    if await (
        await db.execute(
            "SELECT 1 FROM applications WHERE COALESCE(job_id, 0) = ? AND email = ?",
            (job_id, email),
        )
    ).fetchone():
        raise HTTPException(
            409, "You have already applied for this job with this email."
        )

    row = await (
        await db.execute("SELECT * FROM codes WHERE email = ?", (email,))
    ).fetchone()
    if not row or row["expires"] < time.time() or row["tries"] >= 5:
        raise HTTPException(400, "The code has expired. Please request a new one.")
    if row["code"] != applicant.code:
        await db.execute("UPDATE codes SET tries = tries + 1 WHERE email = ?", (email,))
        raise HTTPException(400, "That code is not correct.")

    data = await cv.read(MAX_CV_BYTES + 1)
    if len(data) > MAX_CV_BYTES:
        raise HTTPException(413, "The CV must be 5 MB or smaller.")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(400, "The CV must be a PDF file.")

    try:
        await db.execute(
            "INSERT INTO applications (job_id, name, email, phone, created_at) VALUES (?, ?, ?, ?, ?)",
            (job_id or None, applicant.name, email, applicant.phone, time.time()),
        )
    except sqlite3.IntegrityError:
        raise HTTPException(
            409, "You have already applied for this job with this email."
        )
    await db.execute("DELETE FROM codes WHERE email = ?", (email,))
    # The CV is only emailed, never stored; sent in the background so the request doesn't wait on it.
    background_tasks.add_task(send_application_task, applicant, job["title"], data)
    logger.info("Application received for job {}", job_id)
    return {"ok": True}


async def send_application_task(applicant, job_title, data):
    try:
        await send_application(applicant, job_title, data)
    except Exception as error:
        logger.error("Could not email application: {!r}", error)
