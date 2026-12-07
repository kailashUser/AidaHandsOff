"""
AIDA HandsOff - settings and folders.

All settings come from .env (see .env.example). Folders are created on first use:

    data/inbox/      drop files here (or let an Outlook rule save attachments here) - the watcher picks them up
    data/uploads/    every received file, kept as received
    data/outbox/     what a person approved: claim e-mails (.eml), tracking sheets, crew upload files
    data/aida.db     jobs, results, approvals, AI cost log (SQLite)
"""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA = Path(os.getenv("AIDA_DATA_DIR", ROOT / "data"))
INBOX = DATA / "inbox"
UPLOADS = DATA / "uploads"
OUTBOX = DATA / "outbox"
DB_PATH = DATA / "aida.db"
SAMPLES = ROOT / "samples"

for _d in (DATA, INBOX, UPLOADS, OUTBOX):
    _d.mkdir(parents=True, exist_ok=True)

# Claude
MODEL = os.getenv("AIDA_AI_MODEL", "claude-opus-5-5")
EFFORT = os.getenv("AIDA_AI_EFFORT", "medium")
AI_FALLBACKS = os.getenv("AIDA_AI_FALLBACKS", "1") == "1"  # server-side fallback model on a policy decline

# PDPA: crew lists hold passport / seaman's book numbers and dates of birth.
# 0 (default) = crew files are never sent to Claude. Excel/CSV crew lists are read by column mapping on our server;
# PDF / scanned crew lists are refused until the Digital team approves and this is set to 1.
ALLOW_CREW_TO_AI = os.getenv("AIDA_ALLOW_CREW_TO_AI", "0") == "1"

# Commission check
COMMISSION_AMOUNT_TOLERANCE_USD = float(os.getenv("AIDA_COMM_TOLERANCE_USD", "1.00"))
COMMISSION_RATE_TOLERANCE_PCT = float(os.getenv("AIDA_COMM_RATE_TOLERANCE_PCT", "0.01"))
COSCO_CLAIM_TO = os.getenv("AIDA_COSCO_CLAIM_TO", "commission.claims@example.com")
CLAIM_FROM = os.getenv("AIDA_CLAIM_FROM", "agency.finance@example.com")
AGENCY_NAME = os.getenv("AIDA_AGENCY_NAME", "the Agency")

# Tracking
TRACKING_DELAY_DAYS = int(os.getenv("AIDA_TRACKING_DELAY_DAYS", "1"))  # ETA moved later by more than this = delay
TRACKING_OLD_TRIP_DAYS = int(os.getenv("AIDA_TRACKING_OLD_TRIP_DAYS", "60"))  # carrier dates all older = an earlier trip

# Crew
CREW_EXPIRY_WARN_DAYS = int(os.getenv("AIDA_CREW_EXPIRY_WARN_DAYS", "90"))
HOME_NATIONALITY = os.getenv("AIDA_HOME_NATIONALITY", "Sri Lankan")   # crew of other nationalities need a visa on arrival
CREW_RATE_CARD = Path(os.getenv("AIDA_CREW_RATE_CARD", DATA / "demo" / "crew" / "Crew rate card - SAMPLE.csv"))

# ROI baselines (minutes per job by hand vs with AIDA). PLACEHOLDERS - replace with the times measured with each team.
BASELINE_MIN = {
    "COMMISSION": float(os.getenv("AIDA_BASELINE_COMMISSION_MIN", "240")),
    "CREW": float(os.getenv("AIDA_BASELINE_CREW_MIN", "45")),
    "TRACKING": float(os.getenv("AIDA_BASELINE_TRACKING_MIN", "90")),
}
AIDA_MIN = {
    "COMMISSION": float(os.getenv("AIDA_AIDA_COMMISSION_MIN", "10")),
    "CREW": float(os.getenv("AIDA_AIDA_CREW_MIN", "5")),
    "TRACKING": float(os.getenv("AIDA_AIDA_TRACKING_MIN", "5")),
}
BASELINES_MEASURED = os.getenv("AIDA_BASELINES_MEASURED", "0") == "1"

# Teams: a Workflows "post to a channel when a webhook request is received" URL (or an incoming webhook)
TEAMS_WEBHOOK_URL = os.getenv("AIDA_TEAMS_WEBHOOK_URL", "")
