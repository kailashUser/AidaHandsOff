"""
AIDA HandsOff - job store (SQLite).

A job is one received file going through:  RECEIVED -> READY (result + suggested action) -> APPROVED / REJECTED
Failures stop at FAILED with the reason. Every change is written to the audit table with who did it.
"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from aida.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS job (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    task         TEXT,                 -- COMMISSION | TRACKING | CREW | UNKNOWN
    status       TEXT NOT NULL,        -- RECEIVED | READY | APPROVED | REJECTED | FAILED
    source       TEXT,                 -- upload | inbox | email
    file_name    TEXT,
    file_path    TEXT,
    extra_files  TEXT,                 -- JSON list of paths (e.g. the LogixEN export for a commission check)
    classified_by TEXT,                -- rules | ai | person
    summary      TEXT,
    result       TEXT,                 -- JSON
    outputs      TEXT,                 -- JSON list of files written on approval
    error        TEXT,
    created_at   TEXT,
    updated_at   TEXT,
    decided_by   TEXT,
    decided_at   TEXT,
    decision_note TEXT
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER, at TEXT, who TEXT, action TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, feature TEXT, model TEXT, job_id INTEGER,
    input_tokens INTEGER, output_tokens INTEGER, cache_write_tokens INTEGER, cache_read_tokens INTEGER, cost_usd REAL
);
CREATE TABLE IF NOT EXISTS claim (
    id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER, principal TEXT, reference TEXT, period TEXT,
    claim_usd REAL, recovered_usd REAL DEFAULT 0, agreed_usd REAL DEFAULT 0,
    status TEXT,                       -- CLAIMED | ACKNOWLEDGED | AGREED | RECOVERED | DISPUTED | CLOSED
    created_at TEXT, updated_at TEXT, updated_by TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS tracking_snapshot (
    ref TEXT PRIMARY KEY, carrier TEXT, status TEXT, eta TEXT, location TEXT, checked_at TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS mail_seen (       -- mailbox messages already picked up (AIDA never moves or flags mail)
    message_id TEXT PRIMARY KEY, job_id INTEGER, subject TEXT, picked_at TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(SCHEMA)
        cols = {r["name"] for r in con.execute("PRAGMA table_info(claim)")}
        if "agreed_usd" not in cols:  # databases created before the reply reader
            con.execute("ALTER TABLE claim ADD COLUMN agreed_usd REAL DEFAULT 0")


def audit(job_id: int | None, who: str, action: str, detail: str = ""):
    with connect() as con:
        con.execute("INSERT INTO audit (job_id, at, who, action, detail) VALUES (?,?,?,?,?)",
                    (job_id, now(), who, action, detail[:2000]))


def create_job(file_name: str, file_path: str, source: str, extra_files: list[str] | None = None,
               who: str = "system") -> int:
    with connect() as con:
        cur = con.execute(
            "INSERT INTO job (status, source, file_name, file_path, extra_files, created_at, updated_at) "
            "VALUES ('RECEIVED',?,?,?,?,?,?)",
            (source, file_name, file_path, json.dumps(extra_files or []), now(), now()))
        job_id = cur.lastrowid
    audit(job_id, who, "RECEIVED", f"{file_name} via {source}")
    return job_id


def update_job(job_id: int, **fields):
    if not fields:
        return
    for k in ("result", "outputs", "extra_files"):
        if k in fields and not isinstance(fields[k], str) and fields[k] is not None:
            fields[k] = json.dumps(fields[k], default=str)
    fields["updated_at"] = now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with connect() as con:
        con.execute(f"UPDATE job SET {cols} WHERE id = ?", (*fields.values(), job_id))


def _row(r: sqlite3.Row | None) -> dict | None:
    if r is None:
        return None
    d = dict(r)
    for k in ("result", "outputs", "extra_files"):
        if d.get(k):
            try:
                d[k] = json.loads(d[k])
            except (TypeError, ValueError):
                pass
    return d


def get_job(job_id: int) -> dict | None:
    with connect() as con:
        return _row(con.execute("SELECT * FROM job WHERE id = ?", (job_id,)).fetchone())


def list_jobs(limit: int = 100) -> list[dict]:
    with connect() as con:
        rows = con.execute("SELECT id, task, status, source, file_name, summary, created_at, updated_at, decided_by "
                           "FROM job ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def job_audit(job_id: int) -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute("SELECT at, who, action, detail FROM audit WHERE job_id = ? ORDER BY id",
                                             (job_id,)).fetchall()]


def log_ai_usage(feature: str, model: str, job_id: int | None, usage: dict, cost: float):
    with connect() as con:
        con.execute("INSERT INTO ai_usage (at, feature, model, job_id, input_tokens, output_tokens, cache_write_tokens, "
                    "cache_read_tokens, cost_usd) VALUES (?,?,?,?,?,?,?,?,?)",
                    (now(), feature, model, job_id, usage.get("input_tokens", 0), usage.get("output_tokens", 0),
                     usage.get("cache_creation_input_tokens", 0), usage.get("cache_read_input_tokens", 0), cost))


def ai_usage_summary() -> dict:
    with connect() as con:
        r = con.execute("SELECT COUNT(*) n, COALESCE(SUM(cost_usd),0) c FROM ai_usage").fetchone()
        by = con.execute("SELECT feature, COUNT(*) n, SUM(cost_usd) c FROM ai_usage GROUP BY feature").fetchall()
    return {"calls": r["n"], "cost_usd": round(r["c"], 4),
            "by_feature": {b["feature"]: {"calls": b["n"], "cost_usd": round(b["c"] or 0, 4)} for b in by}}


def get_snapshot(ref: str) -> dict | None:
    with connect() as con:
        r = con.execute("SELECT * FROM tracking_snapshot WHERE ref = ?", (ref,)).fetchone()
    return dict(r) if r else None


def save_snapshot(ref: str, carrier: str, status: str, eta: str | None, location: str | None, data: dict):
    with connect() as con:
        con.execute("INSERT INTO tracking_snapshot (ref, carrier, status, eta, location, checked_at, data) "
                    "VALUES (?,?,?,?,?,?,?) ON CONFLICT(ref) DO UPDATE SET carrier=excluded.carrier, "
                    "status=excluded.status, eta=excluded.eta, location=excluded.location, "
                    "checked_at=excluded.checked_at, data=excluded.data",
                    (ref, carrier, status, eta, location, now(), json.dumps(data, default=str)))


# ----------------------------------------------------------------------------- claim tracker
CLAIM_STATUSES = ("CLAIMED", "ACKNOWLEDGED", "AGREED", "RECOVERED", "DISPUTED", "CLOSED")


def create_claim(job_id: int, principal: str, reference: str | None, period: str | None, claim_usd: float,
                 who: str) -> int:
    with connect() as con:
        cur = con.execute("INSERT INTO claim (job_id, principal, reference, period, claim_usd, status, created_at, "
                          "updated_at, updated_by) VALUES (?,?,?,?,?, 'CLAIMED', ?,?,?)",
                          (job_id, principal, reference, period, claim_usd, now(), now(), who))
        cid = cur.lastrowid
    audit(job_id, who, "CLAIM_CREATED", f"claim {cid}: USD {claim_usd:,.2f}")
    return cid


def update_claim(claim_id: int, status: str, who: str, recovered_usd: float | None = None, note: str = "",
                 agreed_usd: float | None = None):
    if status not in CLAIM_STATUSES:
        raise ValueError(f"status must be one of {CLAIM_STATUSES}")
    with connect() as con:
        r = con.execute("SELECT job_id, claim_usd FROM claim WHERE id = ?", (claim_id,)).fetchone()
        if r is None:
            raise KeyError(claim_id)
        if status == "RECOVERED" and recovered_usd is None:
            recovered_usd = r["claim_usd"]
        con.execute("UPDATE claim SET status = ?, recovered_usd = COALESCE(?, recovered_usd), "
                    "agreed_usd = COALESCE(?, agreed_usd), updated_at = ?, updated_by = ?, note = ? WHERE id = ?",
                    (status, recovered_usd, agreed_usd, now(), who, note, claim_id))
    audit(r["job_id"], who, f"CLAIM_{status}", note or (f"recovered USD {recovered_usd:,.2f}" if recovered_usd else ""))


def list_claims() -> list[dict]:
    with connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM claim ORDER BY id DESC").fetchall()]


def kpis() -> dict:
    with connect() as con:
        j = con.execute("SELECT SUM(status='READY') ready, SUM(status='APPROVED') approved, COUNT(*) n FROM job").fetchone()
        c = con.execute("SELECT COALESCE(SUM(claim_usd),0) claimed, COALESCE(SUM(recovered_usd),0) recovered, "
                        "COALESCE(SUM(CASE WHEN status IN ('CLAIMED','ACKNOWLEDGED','AGREED') THEN claim_usd END),0) open_usd, "
                        "COALESCE(SUM(agreed_usd),0) agreed "
                        "FROM claim").fetchone()
        by_task = con.execute("SELECT task, COUNT(*) n FROM job WHERE status='APPROVED' GROUP BY task").fetchall()
    return {"waiting": j["ready"] or 0, "approved": j["approved"] or 0, "jobs": j["n"],
            "claimed_usd": round(c["claimed"], 2), "recovered_usd": round(c["recovered"], 2),
            "open_claim_usd": round(c["open_usd"], 2), "agreed_usd": round(c["agreed"], 2), "approved_by_task": {r["task"]: r["n"] for r in by_task},
            "ai": ai_usage_summary()}


# ----------------------------------------------------------------------------- mailbox pick-ups
def mail_seen_ids() -> set[str]:
    with connect() as con:
        return {r["message_id"] for r in con.execute("SELECT message_id FROM mail_seen")}


def mark_mail_seen(message_id: str, job_id: int | None, subject: str):
    with connect() as con:
        con.execute("INSERT OR REPLACE INTO mail_seen (message_id, job_id, subject, picked_at) VALUES (?,?,?,?)",
                    (message_id, job_id, subject[:300], now()))


def open_crew_jobs(exclude_job: int | None = None) -> list[dict]:
    """crew jobs waiting approval or approved - to spot crew already on another job"""
    with connect() as con:
        rows = con.execute("SELECT id, status, result FROM job WHERE task = 'CREW' AND status IN ('READY','APPROVED')"
                           " AND id != ?", (exclude_job or -1,)).fetchall()
    return [_row(r) for r in rows]
