import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from loguru import logger
from config.config import settings
from config.models import ApplicationPatch, Forgot, JobIn, Login, Reset
from utility.auth import jwt_auth
from utility.db import get_db
from utility.mail import send_reset
from utility.utils import check_password, hash_password

router = APIRouter(prefix="/api/admin")
require_admin = Depends(
    jwt_auth.get_current_user
)  # one check, used on every route below that needs a login


@router.post("/login")
async def login(body: Login, request: Request, db=Depends(get_db)):
    ip = request.client.host
    admin = await (
        await db.execute("SELECT * FROM admin WHERE email = ?", (body.email.lower(),))
    ).fetchone()
    if not admin or not check_password(body.password, admin["password_hash"]):
        logger.warning("Admin login failed ({})", ip)
        raise HTTPException(401, "Wrong email or password.")
    return {
        "token": jwt_auth.create_access_token(
            {"type": "admin", "sub": admin["email"], "password_version": jwt_auth.fingerprint(admin)}
        )
    }


@router.post("/forgot")
async def forgot(body: Forgot, db=Depends(get_db)):
    admin = await (
        await db.execute("SELECT * FROM admin WHERE email = ?", (body.email.lower(),))
    ).fetchone()
    if admin:
        link = f"{settings.site_url.rstrip('/')}/admin/reset?token={jwt_auth.create_access_token({'type': 'reset', 'sub': admin['email'], 'password_version': jwt_auth.fingerprint(admin)}, timedelta(minutes=30))}"
        try:
            await send_reset(admin["email"], link)
        except Exception as error:
            logger.error("Could not send reset email: {!r}", error)
    # same answer whether or not the email is the admin's
    return {"ok": True}


@router.post("/reset")
async def reset(body: Reset, db=Depends(get_db)):
    admin = await jwt_auth.verify(body.token, "reset", db)
    if not admin:
        raise HTTPException(400, "This reset link is invalid or has expired.")
    await db.execute(
        "UPDATE admin SET password_hash = ? WHERE id = 1",
        (hash_password(body.password),),
    )
    return {"ok": True}


@router.get("/me", dependencies=[require_admin])
async def me(who=Depends(jwt_auth.get_current_user)):
    return {"email": who["email"]}


@router.get("/jobs", dependencies=[require_admin])
async def all_jobs(db=Depends(get_db)):
    cursor = await db.execute(
        "SELECT j.*, (SELECT COUNT(*) FROM applications WHERE job_id = j.id) AS applicants FROM jobs j ORDER BY id DESC"
    )
    return [dict(row) for row in await cursor.fetchall()]


@router.post("/jobs", dependencies=[require_admin])
async def create_job(job: JobIn, db=Depends(get_db)):
    cursor = await db.execute(
        "INSERT INTO jobs (title, location, type, description, open, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (job.title, job.location, job.type, job.description, job.open, time.time()),
    )
    return {"id": cursor.lastrowid}


@router.put("/jobs/{job_id}", dependencies=[require_admin])
async def update_job(job_id: int, job: JobIn, db=Depends(get_db)):
    cursor = await db.execute(
        "UPDATE jobs SET title = ?, location = ?, type = ?, description = ?, open = ? WHERE id = ?",
        (job.title, job.location, job.type, job.description, job.open, job_id),
    )
    if not cursor.rowcount:
        raise HTTPException(404, "Job not found.")
    return {"ok": True}


# Deleting a job also deletes its applications.
@router.delete("/jobs/{job_id}", dependencies=[require_admin])
async def delete_job(job_id: int, db=Depends(get_db)):
    cursor = await db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    if not cursor.rowcount:
        raise HTTPException(404, "Job not found.")
    return {"ok": True}


@router.get("/applications", dependencies=[require_admin])
async def applications(db=Depends(get_db)):
    cursor = await db.execute(
        "SELECT a.id, a.job_id, COALESCE(j.title, 'General application') AS job_title, a.name, a.email, a.phone, a.done, a.created_at "
        "FROM applications a LEFT JOIN jobs j ON j.id = a.job_id ORDER BY a.id DESC"
    )
    return [dict(row) for row in await cursor.fetchall()]


@router.patch("/applications/{application_id}", dependencies=[require_admin])
async def mark_done(application_id: int, body: ApplicationPatch, db=Depends(get_db)):
    cursor = await db.execute(
        "UPDATE applications SET done = ? WHERE id = ?", (body.done, application_id)
    )
    if not cursor.rowcount:
        raise HTTPException(404, "Applicant not found.")
    return {"ok": True}


@router.delete("/applications/{application_id}", dependencies=[require_admin])
async def delete_application(application_id: int, db=Depends(get_db)):
    cursor = await db.execute(
        "DELETE FROM applications WHERE id = ?", (application_id,)
    )
    if not cursor.rowcount:
        raise HTTPException(404, "Applicant not found.")
    return {"ok": True}
