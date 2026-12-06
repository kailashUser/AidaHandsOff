r"""
AIDA HandsOff - demo inbox for the crew mailbox filter (used when Microsoft 365 is not set up).

Writes .eml files to data/inbox/crew: crew requests, other mail, and two "unsure" ones that only Claude can settle.
All names, numbers and companies are invented.

    .venv\Scripts\python tools\make_crew_inbox.py
"""
import sys
from datetime import datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from aida import config  # noqa: E402

OUT = config.INBOX / "crew"
CREW_TXT = ROOT / "data" / "demo" / "crew" / "Crew change email - copy and send.txt"

MAILS = [
    ("Crewing Department <crewing@bluecrest-sample.example>",
     "[TEST] Crew change - MV CORAL HORIZON - Colombo - ETA 10 Dec 2026", None),
    ("Accounts <accounts@portservices-sample.example>", "Invoice INV-2026-0912 - port disbursement MV CORAL HORIZON",
     "Dear Sir,\n\nPlease find attached our invoice for port disbursements. Payment due in 30 days.\n\nAccounts"),
    ("Priya Example <ops@lineagent-sample.example>", "Automatic reply: Vessel schedule week 50",
     "I am out of the office until 15 December with limited access to e-mail."),
    ("Marine HR <hr@oceanstar-sample.example>", "MT BLUE MARLIN - 2 joiners Hambantota 14 Dec",
     "Dear Agent,\n\nPlease arrange for 2 joiners for MT BLUE MARLIN at Hambantota, vessel ETA 14 Dec 2026.\n\n"
     "1 | KAMAL SAMPLEDASA | Chief Officer | Sri Lankan | 11-02-1985 | N7100001 | 01-01-2031 | CDC-LK-91001 | 01-01-2030\n"
     "2 | ALI TESTKHAN | Oiler | Pakistani | 03-03-1992 | P7100002 | 05-05-2030 | CDC-PK-91002 | 05-05-2029\n\n"
     "Immigration, airport transfer and launch boat (1 trip) please.\n\nRegards,\nMarine HR"),
    ("Fleet Operations <fleet@bluecrest-sample.example>", "MV SEA ORCHID - Master unwell, arriving Colombo",
     "Dear Agent,\n\nThe Master of MV SEA ORCHID is unwell. Owners want him to go ashore at Colombo for a hospital "
     "check and, if the doctor agrees, fly home; a relieving Master will follow. Vessel ETA Colombo 12 Dec 2026 "
     "at anchorage. Please advise what you need from us.\n\nFleet Operations"),
    ("Fleet Operations <fleet@bluecrest-sample.example>", "MV SEA ORCHID - fresh water and provisions at Colombo",
     "Dear Agent,\n\nPlease arrange 150 t fresh water and crew provisions (list attached) for MV SEA ORCHID at "
     "Colombo anchorage on 12 Dec 2026. Delivery by launch.\n\nFleet Operations"),
]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    body0 = CREW_TXT.read_text(encoding="utf-8").split("-" * 96, 1)[1].strip("\n")
    now = datetime.now().astimezone()
    for i, (frm, subj, body) in enumerate(MAILS):
        m = EmailMessage()
        m["From"], m["To"], m["Subject"] = frm, "aida-crew-test@example.com", subj
        m["Date"] = format_datetime(now - timedelta(minutes=17 * i))
        m["Message-ID"] = make_msgid("sample.example")
        m.set_content(body or body0)
        p = OUT / f"{i + 1:02d} {''.join(c for c in subj if c.isalnum() or c in ' -')[:60].strip()}.eml"
        p.write_bytes(bytes(m))
        print("written", p.name)


if __name__ == "__main__":
    main()
