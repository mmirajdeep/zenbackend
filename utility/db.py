import asyncio

import aiosqlite

from config.config import settings
from utility.utils import DB_FILE, hash_password

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY, title TEXT NOT NULL, location TEXT NOT NULL, type TEXT NOT NULL,
    description TEXT NOT NULL, open INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY, job_id INTEGER REFERENCES jobs(id) ON DELETE CASCADE,
    name TEXT NOT NULL, email TEXT NOT NULL, phone TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS one_per_job ON applications(COALESCE(job_id, 0), email);
CREATE TABLE IF NOT EXISTS codes (
    email TEXT PRIMARY KEY, code TEXT NOT NULL, expires REAL NOT NULL, tries INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS hits (key TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS admin (
    id INTEGER PRIMARY KEY CHECK (id = 1), email TEXT NOT NULL, password_hash TEXT NOT NULL);
"""

_db: aiosqlite.Connection | None = None
_lock = asyncio.Lock()


# Create the tables, and the admin account the first time (from ADMIN_EMAIL / ADMIN_PASSWORD).
async def init_db() -> None:
    global _db
    _db = await aiosqlite.connect(DB_FILE)
    _db.row_factory = aiosqlite.Row
    await _db.execute("PRAGMA foreign_keys = ON")
    # write-ahead logging: a kill mid-write leaves a recoverable database instead of a corrupt one
    await _db.execute("PRAGMA journal_mode = WAL")
    # older databases required a job for every application; a general application has none (job_id NULL)
    old = await (
        await _db.execute(
            "SELECT 1 FROM pragma_table_info('applications') WHERE name = 'job_id' AND \"notnull\""
        )
    ).fetchone()
    if old:
        await _db.executescript(
            "DROP INDEX IF EXISTS one_per_job; ALTER TABLE applications RENAME TO applications_old;"
        )
    # codes expire in 10 minutes anyway, so an old `code_hash` column is just dropped, not migrated
    await _db.executescript("DROP TABLE IF EXISTS codes;")
    await _db.executescript(SCHEMA)
    if old:
        await _db.executescript(
            "INSERT INTO applications SELECT id, job_id, name, email, phone, done, created_at FROM applications_old;"
            "DROP TABLE applications_old;"
        )
    if (
        settings.admin_password
        and not await (await _db.execute("SELECT 1 FROM admin")).fetchone()
    ):
        await _db.execute(
            "INSERT INTO admin VALUES (1, ?, ?)",
            (settings.admin_email.lower(), hash_password(settings.admin_password)),
        )
    await _db.commit()


async def close_db() -> None:
    await _db.close()


# One connection for the whole app, one request through it at a time.
async def get_db():
    async with _lock:
        try:
            yield _db
        finally:
            await _db.commit()
