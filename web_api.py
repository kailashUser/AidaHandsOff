"""
AIDA HandsOff - web app and API.

    run_web.bat            (or: .venv\\Scripts\\python -m uvicorn web_api:app --port 8020)
    http://localhost:8020  home  |  /web/commission.html  commission compare

The AI proposes, a person approves: nothing is written to the outbox, a claim or a live system before Approve.
"""
import logging
import os
import shutil
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from aida import ai, config, store
from aida import mailbox, tracking_providers
from aida.tasks import commission, crew, tracking

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("aida.web")
ROOT = Path(__file__).resolve().parent
store.init()

app = FastAPI(title="AIDA HandsOff")
app.mount("/web", StaticFiles(directory=ROOT / "web", html=True), name="web")


@app.get("/")
def home():
    return RedirectResponse("/web/index.html")


def _safe_name(name: str) -> str:
    return "".join(ch for ch in Path(name or "file").name if ch.isalnum() or ch in "._- ") or "file"


@app.get("/api/status")
def status():
    k = store.kpis()
    saved_min = sum((config.BASELINE_MIN[t] - config.AIDA_MIN[t]) * n for t, n in k["approved_by_task"].items()
                    if t in config.BASELINE_MIN)
    return {"ai": ai.ai_status(), "kpis": k, "teams": bool(config.TEAMS_WEBHOOK_URL),
            "tracking_provider": os.getenv("AIDA_TRACKING_PROVIDER", "demo"),
            "tracking_live": tracking_providers.live_configured(),
            "mailbox": mailbox.status(), "hours_saved": round(saved_min / 60, 1),
            "baselines": {"manual_min": config.BASELINE_MIN, "aida_min": config.AIDA_MIN,
                          "measured": config.BASELINES_MEASURED}}


# ----------------------------------------------------------------------------- commission
ALLOWED = {".xlsx", ".xlsm", ".xls", ".csv", ".pdf"}


def _check_uploads(files: list[UploadFile]) -> list[str]:
    if not files:
        raise HTTPException(400, "Add the files to compare.")
    if len(files) > 8:
        raise HTTPException(400, "Up to 8 files at a time.")
    names = [_safe_name(f.filename) for f in files]
    for n in names:
        if Path(n).suffix.lower() not in ALLOWED:
            raise HTTPException(400, f"{n}: send PDF, Excel or CSV.")
    if len(set(n.lower() for n in names)) != len(names):
        raise HTTPException(400, "Two files have the same name.")
    return names


@app.post("/api/commission/classify")
def commission_classify(files: list[UploadFile] = File(...)):
    """what each dropped file is (Logix / principal, import / export) - shown before Compare."""
    import tempfile
    names = _check_uploads(files)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for up, n in zip(files, names):
            p = Path(tmp) / n
            with p.open("wb") as f:
                shutil.copyfileobj(up.file, f)
            kind, direction = commission.classify(p)
            out.append({"file": n, "kind": kind, "direction": direction})
    return out


@app.post("/api/commission")
def commission_run(files: list[UploadFile] = File(...), who: str = Form("user")):
    names = _check_uploads(files)
    job_id = store.create_job(", ".join(names), "", "upload", who=who)
    folder = config.UPLOADS / f"job{job_id}"
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for up, n in zip(files, names):
        p = folder / n
        with p.open("wb") as f:
            shutil.copyfileobj(up.file, f)
        paths.append(p)
    store.update_job(job_id, task="COMMISSION", file_path=str(folder), extra_files=[str(p) for p in paths],
                     classified_by="rules")
    try:
        result = commission.run(paths, job_id)
    except (ValueError, ai.AIError) as e:
        store.update_job(job_id, status="FAILED", error=str(e))
        store.audit(job_id, "aida", "FAILED", str(e))
        raise HTTPException(422, str(e))
    except Exception as e:  # unexpected: keep the job, show the reason
        log.exception("commission job %s failed", job_id)
        store.update_job(job_id, status="FAILED", error=f"{type(e).__name__}: {e}")
        raise HTTPException(500, f"Could not compare the files: {e}")
    store.update_job(job_id, status="READY", result=result, summary=result["summary"])
    store.audit(job_id, "aida", "READY", result["summary"])
    return job_detail(job_id)


# ----------------------------------------------------------------------------- shipment tracking
_credits_cache = {"at": 0.0, "val": None}


@app.get("/api/tracking/credits")
def tracking_credits():
    import time
    if not tracking_providers.live_configured():
        return {"live": False}
    if time.monotonic() - _credits_cache["at"] > 60:
        try:
            c = tracking_providers.get_provider().credits()
        except Exception:
            c = None
        _credits_cache.update(at=time.monotonic(), val=c)
    c = _credits_cache["val"] or {}
    return {"live": True, "provider": "SafeCube", "credits": c.get("credits"), "initial": c.get("creditsInitial"),
            "valid_to": str(c.get("validityDateEnd") or "")[:10] or None}


@app.post("/api/tracking")
def tracking_run(file: UploadFile | None = File(None), text: str = Form(""), demo_day: int = Form(0),
                 who: str = Form("user"), source: str = Form("")):
    name = _safe_name(file.filename) if file is not None and file.filename else "pasted text"
    if file is not None and file.filename and Path(name).suffix.lower() not in ALLOWED | {".txt", ".eml"}:
        raise HTTPException(400, f"{name}: send Excel, CSV, PDF, .txt or .eml.")
    if not (file is not None and file.filename) and not text.strip():
        raise HTTPException(400, "Upload a file or paste the shipment numbers.")
    job_id = store.create_job(name, "", "upload", who=who)
    path = None
    if file is not None and file.filename:
        folder = config.UPLOADS / f"job{job_id}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / name
        with path.open("wb") as f:
            shutil.copyfileobj(file.file, f)
    store.update_job(job_id, task="TRACKING", file_path=str(path or ""), classified_by="person")
    try:
        result = tracking.run(path, text, job_id, demo_day=max(0, min(demo_day, 10)), source=source or None)
    except (ValueError, ai.AIError) as e:
        store.update_job(job_id, status="FAILED", error=str(e))
        store.audit(job_id, "aida", "FAILED", str(e))
        raise HTTPException(422, str(e))
    except Exception as e:
        log.exception("tracking job %s failed", job_id)
        store.update_job(job_id, status="FAILED", error=f"{type(e).__name__}: {e}")
        raise HTTPException(500, f"Could not track the shipments: {e}")
    store.update_job(job_id, status="READY", result=result, summary=result["summary"])
    store.audit(job_id, "aida", "READY", result["summary"])
    return job_detail(job_id)


# ----------------------------------------------------------------------------- crew change e-mails
def _crew_job(raw: bytes, name: str, source: str, who: str, message_id: str | None = None) -> dict:
    job_id = store.create_job(name, "", source, who=who)
    folder = config.UPLOADS / f"job{job_id}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name if name.lower().endswith((".eml", ".txt")) else name + ".eml")
    path.write_bytes(raw)
    store.update_job(job_id, task="CREW", file_path=str(path), classified_by="person" if source == "upload" else "rules")
    if message_id:
        store.mark_mail_seen(message_id, job_id, name)
    try:
        result = crew.run(raw, path.name, job_id)
    except (ValueError, ai.AIError) as e:
        store.update_job(job_id, status="FAILED", error=str(e))
        store.audit(job_id, "aida", "FAILED", str(e))
        raise HTTPException(422, str(e))
    except Exception as e:
        log.exception("crew job %s failed", job_id)
        store.update_job(job_id, status="FAILED", error=f"{type(e).__name__}: {e}")
        raise HTTPException(500, f"Could not read the crew e-mail: {e}")
    result["reply"]["filled"] = crew.fill_reply(result["reply"]["body"], result["request"], result["charges"])
    store.update_job(job_id, status="READY", result=result, summary=result["summary"])
    store.audit(job_id, "aida", "READY", result["summary"] + " | " + "; ".join(result["privacy"]))
    return job_detail(job_id)


@app.post("/api/crew")
def crew_run(file: UploadFile | None = File(None), text: str = Form(""), who: str = Form("user")):
    if file is not None and file.filename:
        name = _safe_name(file.filename)
        ext = Path(name).suffix.lower()
        if ext == ".msg":
            raise HTTPException(400, "Outlook .msg files are not supported yet - in Outlook use File > Save As > Text Only (.txt), "
                                     "or copy the e-mail into the paste box, or let AIDA read the mailbox.")
        if ext not in (".eml", ".txt"):
            raise HTTPException(400, f"{name}: send the e-mail as .eml or .txt, or paste the text.")
        return _crew_job(file.file.read(), name, "upload", who)
    if not text.strip():
        raise HTTPException(400, "Drop the crew e-mail (.eml) or paste its text.")
    return _crew_job(text.encode("utf-8"), "pasted e-mail.txt", "upload", who)


@app.get("/api/mailbox")
def mailbox_status():
    return mailbox.status()


@app.post("/api/mailbox/check")
def mailbox_check():
    try:
        return {"messages": mailbox.list_new()}
    except mailbox.MailboxError as e:
        raise HTTPException(502, str(e))


class MailPick(BaseModel):
    message_id: str
    subject: str = ""
    who: str = "user"


@app.post("/api/mailbox/read")
def mailbox_read(m: MailPick):
    try:
        raw = mailbox.fetch_mime(m.message_id)
    except mailbox.MailboxError as e:
        raise HTTPException(502, str(e))
    name = _safe_name((m.subject or "mailbox e-mail")[:80]) + ".eml"
    return _crew_job(raw, name, "mailbox", m.who, message_id=m.message_id)


class CrewEdit(BaseModel):
    request: dict
    who: str = "user"


@app.post("/api/crew/{job_id}/recheck")
def crew_recheck(job_id: int, e: CrewEdit):
    """the person edited the crew grid / services: run the checks and charges again (rules only, no AI)"""
    j = store.get_job(job_id)
    if not j or j["task"] != "CREW":
        raise HTTPException(404, "No such crew job")
    if j["status"] != "READY":
        raise HTTPException(409, f"Job is {j['status']}.")
    r = j["result"]
    ev = crew.evaluate(e.request, job_id)
    r.update(ev)
    r["reply"]["filled"] = crew.fill_reply(r["reply"]["body"], r["request"], r["charges"])
    on = sum(1 for c in r["request"]["crew"] if c["direction"] == "ON")
    r["summary"] = (f"{r['request'].get('vessel') or 'Vessel ?'} {r['request'].get('port') or ''}: {on} on / "
                    f"{len(r['request']['crew']) - on} off, {ev['checks']['block']} to fix, {ev['checks']['warn']} to check, "
                    f"est. USD {ev['total_usd']:,.2f}")
    r["edited_by_person"] = True
    store.update_job(job_id, result=r, summary=r["summary"])
    store.audit(job_id, e.who, "EDITED", r["summary"])
    return job_detail(job_id)


# ----------------------------------------------------------------------------- jobs
@app.get("/api/jobs")
def jobs(limit: int = 100):
    return store.list_jobs(limit)


@app.get("/api/jobs/{job_id}")
def job_detail(job_id: int):
    j = store.get_job(job_id)
    if not j:
        raise HTTPException(404, "No such job")
    j["audit"] = store.job_audit(job_id)
    j["claims"] = [c for c in store.list_claims() if c["job_id"] == job_id]
    j["output_names"] = [Path(p).name for p in (j.get("outputs") or [])]
    return j


class Decision(BaseModel):
    who: str
    note: str = ""
    subject: str = ""
    body: str = ""
    notices: list[dict] | None = None   # tracking: the delay notices as the person left them (unticked = left out)
    post_teams: bool = True


@app.post("/api/jobs/{job_id}/approve")
def approve(job_id: int, d: Decision):
    j = store.get_job(job_id)
    if not j:
        raise HTTPException(404, "No such job")
    if j["status"] != "READY":
        raise HTTPException(409, f"Job is {j['status']} - only READY jobs can be approved.")
    if not d.who.strip():
        raise HTTPException(400, "Enter your name to approve.")
    r = j["result"]
    if j["task"] == "COMMISSION":
        edited = (d.subject, d.body) != (r["email"].get("subject"), r["email"].get("body"))
        files = commission.write_outputs(job_id, r, d.subject, d.body)
        affected = round(r["totals"]["commission_to_recover"] + r["totals"]["commission_at_risk"], 2)
        if d.body.strip() and affected > 0:  # raised with COSCO: follow it up in the claim tracker
            store.create_claim(job_id, "COSCO", f"{r.get('vessel') or ''} {r.get('voyage') or ''}".strip(),
                               " + ".join(s["direction"].lower() for s in r["sections"]), affected, d.who)
        r["email"].update(subject=d.subject, body=d.body, edited_by_person=edited)
    elif j["task"] == "TRACKING":
        notices = d.notices if d.notices is not None else r.get("notices", [])
        notices = [n for n in notices if n.get("body", "").strip()]
        for n in notices:
            try:
                n["to"] = tracking.clean_emails(n.get("to"), strict=True)
            except ValueError as e:
                raise HTTPException(400, f"{n.get('customer')}: {e}. Fix the To address, or leave it empty.")
        teams = "skipped"
        if d.post_teams:
            try:
                teams = tracking.post_to_teams(r["card"])
            except Exception as e:  # keep the approval; say what happened
                teams = f"failed: {e}"
        files = tracking.write_outputs(job_id, r, notices)
        edited = notices != r.get("notices", [])
        r.update(approved_notices=notices, teams_result=teams)
        store.audit(job_id, d.who, "TEAMS", teams)
    elif j["task"] == "CREW":
        if r["checks"]["block"] and not d.note.strip():
            raise HTTPException(400, f"{r['checks']['block']} item(s) still blocked - fix them, or write a note why the "
                                     "job can be created anyway.")
        files = crew.write_outputs(job_id, r, d.who, d.subject, d.body)
        edited = (d.subject, d.body) != (r["reply"].get("subject"), r["reply"].get("filled"))
        r["reply"].update(final_subject=d.subject, final_body=d.body, edited_by_person=edited)
    else:
        raise HTTPException(400, f"Approve is not built for {j['task']} yet.")
    store.update_job(job_id, status="APPROVED", result=r, outputs=files, decided_by=d.who, decided_at=store.now(),
                     decision_note=d.note)
    store.audit(job_id, d.who, "APPROVED", (d.note + " | " if d.note else "") +
                ("edited by person" if edited else "as drafted"))
    return job_detail(job_id)


@app.post("/api/jobs/{job_id}/reject")
def reject(job_id: int, d: Decision):
    j = store.get_job(job_id)
    if not j:
        raise HTTPException(404, "No such job")
    if j["status"] != "READY":
        raise HTTPException(409, f"Job is {j['status']}.")
    if not d.who.strip():
        raise HTTPException(400, "Enter your name to reject.")
    store.update_job(job_id, status="REJECTED", decided_by=d.who, decided_at=store.now(), decision_note=d.note)
    store.audit(job_id, d.who, "REJECTED", d.note)
    return job_detail(job_id)


@app.post("/api/jobs/{job_id}/open/{name}")
def open_in_outlook(job_id: int, name: str):
    """open an approved e-mail draft (.eml) in the desktop mail app on this PC (Outlook opens it as an unsent draft).
    Works because AIDA runs on the person's own machine; the page falls back to a mailto: link otherwise."""
    p = (config.OUTBOX / f"job{job_id}" / _safe_name(name)).resolve()
    if p.suffix.lower() != ".eml" or not p.is_file() or (config.OUTBOX / f"job{job_id}").resolve() not in p.parents:
        raise HTTPException(404, "No such e-mail draft")
    if not hasattr(os, "startfile"):
        raise HTTPException(501, "Opening Outlook directly works on Windows only")
    try:
        os.startfile(str(p))  # noqa: S606 - a file AIDA wrote itself, inside the job's outbox
    except OSError as e:
        raise HTTPException(500, f"Could not open the draft: {e}")
    return {"opened": p.name}


class BulkSend(BaseModel):
    who: str
    names: list[str]


@app.post("/api/jobs/{job_id}/bulk-send-demo")
def bulk_send_demo(job_id: int, b: BulkSend):
    """POC only: records that a person pressed Bulk send. Nothing is sent - real sending needs the Microsoft 365
    Mail.Send permission, which this proof of concept does not have."""
    j = store.get_job(job_id)
    if not j or j["task"] != "TRACKING" or j["status"] != "APPROVED":
        raise HTTPException(409, "Approve the tracking job first.")
    if not b.who.strip():
        raise HTTPException(400, "Enter your name.")
    r = j["result"]
    picked = [n for n in r.get("approved_notices", []) if n.get("customer") in set(b.names)]
    if not picked:
        raise HTTPException(400, "Tick at least one e-mail.")
    r["bulk_send_demo"] = {"who": b.who.strip(), "at": store.now(), "customers": [n["customer"] for n in picked],
                           "with_address": sum(1 for n in picked if n.get("to"))}
    store.update_job(job_id, result=r)
    store.audit(job_id, b.who.strip(), "BULK_SEND_DEMO",
                f"{len(picked)} e-mail(s) marked as sent in the POC - nothing was sent")
    return job_detail(job_id)


@app.get("/api/jobs/{job_id}/files/{name}")
def job_file(job_id: int, name: str):
    p = (config.OUTBOX / f"job{job_id}" / _safe_name(name)).resolve()
    if not p.is_file() or (config.OUTBOX / f"job{job_id}").resolve() not in p.parents:
        raise HTTPException(404, "No such file")
    return FileResponse(p, filename=p.name)


# ----------------------------------------------------------------------------- COSCO's reply (Claude reads it, a person applies it)
@app.post("/api/jobs/{job_id}/reply")
def reply_read(job_id: int, text: str = Form(""), file: UploadFile | None = File(None), who: str = Form("user")):
    j = store.get_job(job_id)
    if not j or j["task"] != "COMMISSION":
        raise HTTPException(404, "No such commission job")
    if j["status"] != "APPROVED":
        raise HTTPException(409, "Approve the job (send the e-mail) before reading COSCO's reply.")
    if file is not None and file.filename:
        raw = file.file.read(2_000_000)
        reply = commission._reply_text(raw, _safe_name(file.filename))
    else:
        reply = text
    if len(reply.strip()) < 20:
        raise HTTPException(400, "Paste COSCO's reply or attach the .eml file.")
    try:
        proposal = commission.read_reply(j["result"], reply, job_id)
    except (ValueError, ai.AIError) as e:
        raise HTTPException(422, str(e))
    r = j["result"]
    r.setdefault("replies", []).append({"at": store.now(), "by": who, "text": reply[:20000], "proposal": proposal,
                                        "applied": False})
    store.update_job(job_id, result=r)
    store.audit(job_id, "aida", "REPLY_READ", f"{proposal['overall']}: agreed USD {proposal['accepted_usd']:,.2f}, "
                                              f"open USD {proposal['open_usd']:,.2f}, rejected USD {proposal['rejected_usd']:,.2f}")
    return job_detail(job_id)


class ReplyApply(BaseModel):
    who: str
    status: str
    agreed_usd: float = 0.0
    note: str = ""


@app.post("/api/jobs/{job_id}/reply/apply")
def reply_apply(job_id: int, a: ReplyApply):
    j = store.get_job(job_id)
    if not j or not (j.get("result") or {}).get("replies"):
        raise HTTPException(404, "No reply read for this job")
    if not a.who.strip():
        raise HTTPException(400, "Enter your name.")
    claims = [c for c in store.list_claims() if c["job_id"] == job_id]
    if not claims:
        raise HTTPException(409, "This job has no follow-up to update.")
    try:
        store.update_claim(claims[0]["id"], a.status, a.who, None, a.note or "updated from COSCO's reply", a.agreed_usd)
    except ValueError as e:
        raise HTTPException(400, str(e))
    r = j["result"]
    r["replies"][-1].update(applied=True, applied_by=a.who, applied_status=a.status, applied_agreed_usd=a.agreed_usd)
    store.update_job(job_id, result=r)
    store.audit(job_id, a.who, "REPLY_APPLIED", f"{a.status}, agreed USD {a.agreed_usd:,.2f}")
    return job_detail(job_id)


# ----------------------------------------------------------------------------- claim tracker
class ClaimUpdate(BaseModel):
    status: str
    who: str
    recovered_usd: float | None = None
    note: str = ""


@app.get("/api/claims")
def claims():
    return store.list_claims()


@app.post("/api/claims/{claim_id}")
def claim_update(claim_id: int, u: ClaimUpdate):
    if not u.who.strip():
        raise HTTPException(400, "Enter your name.")
    try:
        store.update_claim(claim_id, u.status, u.who, u.recovered_usd, u.note)
    except KeyError:
        raise HTTPException(404, "No such claim")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return store.list_claims()


# ----------------------------------------------------------------------------- demo files (local data/demo, see tools/make_demo.py)
DEMO = config.DATA / "demo"


@app.get("/api/demo")
def demo_list():
    """two sets: the real files as received (they agree), and the same files with planted differences."""
    shared = sorted(p.name for p in DEMO.glob("*") if p.is_file() and "DEMO" not in p.name)
    ai_dir = DEMO / "ai"
    return {"demo": shared + sorted(p.name for p in DEMO.glob("*DEMO*") if p.is_file()),
            "real": shared + sorted("real/" + p.name for p in (DEMO / "real").glob("*") if p.is_file()),
            "ai": [n for n in shared if "Export" in n] + sorted("ai/" + p.name for p in ai_dir.glob("*.xlsx")),
            "reply": sorted("ai/" + p.name for p in ai_dir.glob("*.eml")),
            "tracking": sorted("tracking/" + p.name for p in (DEMO / "tracking").glob("*") if p.is_file()),
            "crew": sorted("crew/" + p.name for p in (DEMO / "crew").glob("*.eml"))}


@app.get("/api/tracking/template")
def tracking_template():
    p = DEMO / "tracking" / "AIDA shipment upload template.xlsx"
    if not p.is_file():
        raise HTTPException(404, "Template not built yet - run tools/make_upload_template.py")
    return FileResponse(p, filename=p.name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Cache-Control": "no-store"})   # always the latest template


@app.get("/api/demo/{name:path}")
def demo_file(name: str):
    p = (DEMO / name).resolve()
    if not p.is_file() or DEMO.resolve() not in p.parents:
        raise HTTPException(404, "No such demo file")
    return FileResponse(p, filename=p.name)
