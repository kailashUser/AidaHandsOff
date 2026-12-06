"""
AIDA HandsOff - read the crew test mailbox through Microsoft Graph (read-only).

Set up by IT (docs/IT-request-crew-mailbox.md): an app registration with the Graph *application* permission
Mail.Read, limited to the one test mailbox. AIDA signs in with the client-credentials flow and downloads each new
message as raw MIME (.eml), so a mailbox pick-up and a dropped .eml file go through exactly the same reader.

    AIDA_M365_TENANT_ID / AIDA_M365_CLIENT_ID / AIDA_M365_CLIENT_SECRET / AIDA_CREW_MAILBOX   in .env

AIDA never sends, moves or deletes mail. Which messages were already picked up is remembered locally (mail_seen table).
"""
import email.utils
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from aida import config, store

GRAPH = "https://graph.microsoft.com/v1.0"
_token = {"value": None, "exp": 0.0}


class MailboxError(Exception):
    pass


def settings() -> dict:
    return {"tenant": os.getenv("AIDA_M365_TENANT_ID", "").strip(), "client": os.getenv("AIDA_M365_CLIENT_ID", "").strip(),
            "secret": os.getenv("AIDA_M365_CLIENT_SECRET", "").strip(), "mailbox": os.getenv("AIDA_CREW_MAILBOX", "").strip()}


def configured() -> bool:
    return all(settings().values())


def status() -> dict:
    s = settings()
    return {"configured": configured(), "mailbox": s["mailbox"] or None, "source": source(),
            "demo_inbox": str(DEMO_INBOX) if not configured() else None,
            "missing": [k for k, v in {"AIDA_M365_TENANT_ID": s["tenant"], "AIDA_M365_CLIENT_ID": s["client"],
                                       "AIDA_M365_CLIENT_SECRET": s["secret"], "AIDA_CREW_MAILBOX": s["mailbox"]}.items()
                        if not v]}


def _http(req: urllib.request.Request, raw: bool = False):
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            return body if raw else json.loads(body or b"null")
    except urllib.error.HTTPError as e:
        body = e.read()[:600].decode(errors="replace")
        try:
            j = json.loads(body)
            msg = (j.get("error") or {}).get("message") if isinstance(j.get("error"), dict) else j.get("error_description")
        except Exception:
            msg = body
        if e.code in (401, 403):
            raise MailboxError(f"Microsoft 365 refused access ({e.code}): {msg}. Check the app permission, admin consent "
                               "and that the access policy includes this mailbox.") from e
        raise MailboxError(f"Microsoft Graph error {e.code}: {msg}") from e
    except urllib.error.URLError as e:
        raise MailboxError(f"Microsoft 365 not reachable: {e.reason}") from e


def _get_token() -> str:
    if _token["value"] and time.time() < _token["exp"] - 120:
        return _token["value"]
    s = settings()
    if not configured():
        raise MailboxError("Mailbox not set up yet - missing in .env: " + ", ".join(status()["missing"]))
    data = urllib.parse.urlencode({"client_id": s["client"], "client_secret": s["secret"], "grant_type": "client_credentials",
                                   "scope": "https://graph.microsoft.com/.default"}).encode()
    req = urllib.request.Request(f"https://login.microsoftonline.com/{urllib.parse.quote(s['tenant'])}/oauth2/v2.0/token",
                                 data=data, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"})
    j = _http(req)
    _token.update(value=j["access_token"], exp=time.time() + int(j.get("expires_in", 3600)))
    return _token["value"]


def _graph(path: str, raw: bool = False, **q):
    url = GRAPH + path + ("?" + urllib.parse.urlencode(q, safe="$,: ") if q else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {_get_token()}", "Accept": "application/json"})
    return _http(req, raw=raw)


DEMO_INBOX = config.INBOX / "crew"      # used while Microsoft 365 is not set up: drop .eml files here
_filter_cache: dict[str, dict] = {}     # message id -> filter verdict (so Claude is asked once per e-mail)


def source() -> str:
    return "m365" if configured() else "demo"


def _graph_new(top: int) -> list[dict]:
    box = urllib.parse.quote(settings()["mailbox"])
    # one request: attachment names come with the messages ($expand), not one call per e-mail
    j = _graph(f"/users/{box}/mailFolders/inbox/messages", **{
        "$select": "id,subject,from,receivedDateTime,hasAttachments,bodyPreview", "$orderby": "receivedDateTime desc",
        "$top": str(top), "$expand": "attachments($select=name)"})
    out = []
    for m in j.get("value", []):
        frm = ((m.get("from") or {}).get("emailAddress") or {})
        out.append({"id": m["id"], "subject": m.get("subject") or "(no subject)", "from": frm.get("address"),
                    "from_name": frm.get("name"), "received": m.get("receivedDateTime"),
                    "has_attachments": bool(m.get("hasAttachments")), "preview": m.get("bodyPreview") or "",
                    "attachments": [x.get("name") or "" for x in m.get("attachments") or []]})
    return out


def _demo_new(top: int) -> list[dict]:
    from aida.tasks.crew import read_email
    DEMO_INBOX.mkdir(parents=True, exist_ok=True)
    out = []
    for p in sorted(DEMO_INBOX.glob("*.eml"), key=lambda x: x.stat().st_mtime, reverse=True)[:top]:
        m = read_email(p.read_bytes())
        out.append({"id": "local:" + p.name, "subject": m["subject"] or "(no subject)", "from": m["from"],
                    "from_name": m["from_name"], "received": email.utils.parsedate_to_datetime(m["date"]).isoformat()
                    if m["date"] else None, "has_attachments": bool(m["attachments"]),
                    "preview": re.sub(r"\s+", " ", m["text"])[:255], "attachments": [a["name"] for a in m["attachments"]]})
    return out


def list_new(top: int = 50) -> list[dict]:
    """newest inbox e-mails AIDA has not picked up yet, each with a crew filter verdict (rules, Claude if unsure)"""
    from aida import mail_filter
    msgs = _graph_new(top) if configured() else _demo_new(top)
    seen = store.mail_seen_ids()
    msgs = [m for m in msgs if m["id"] not in seen]
    todo = [m for m in msgs if m["id"] not in _filter_cache]
    mail_filter.classify(todo)
    for m in todo:
        _filter_cache[m["id"]] = m["filter"]
    for m in msgs:
        m["filter"] = _filter_cache[m["id"]]
        m.pop("preview", None)   # not needed in the browser
    return msgs


def fetch_mime(message_id: str) -> bytes:
    """the whole message (body + attachments) as .eml bytes"""
    if message_id.startswith("local:"):
        p = (DEMO_INBOX / message_id[6:]).resolve()
        if DEMO_INBOX.resolve() not in p.parents or not p.is_file():
            raise MailboxError("No such e-mail in the demo inbox")
        return p.read_bytes()
    box = urllib.parse.quote(settings()["mailbox"])
    return _graph(f"/users/{box}/messages/{urllib.parse.quote(message_id)}/$value", raw=True)
