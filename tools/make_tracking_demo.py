"""
Demo input for shipment tracking (synthetic customers and numbers, valid check digits):

    data/demo/tracking/Shipments to track.xlsx     the sheet customer service keeps (containers, BLs, AWBs)
    data/demo/tracking/Customer e-mail.eml          a customer asking about shipments in free text (Claude reads it)

    python tools/make_tracking_demo.py
"""
import random
import sys
from datetime import date, timedelta
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Font, PatternFill  # noqa: E402

from aida import config  # noqa: E402
from aida.tasks.tracking import _ISO_VAL, identify  # noqa: E402
from aida.tracking_providers import DemoProvider  # noqa: E402

random.seed(7)
OUT = config.DATA / "demo" / "tracking"
OUT.mkdir(parents=True, exist_ok=True)


def container(owner: str) -> str:
    body = owner + f"{random.randint(0, 999999):06d}"
    total = sum((_ISO_VAL[c] if c.isalpha() else int(c)) * (2 ** i) for i, c in enumerate(body))
    return body + str(total % 11 % 10)


def awb(prefix: str) -> str:
    s7 = random.randint(1000000, 9999999)
    return f"{prefix}-{s7}{s7 % 7}"


CUSTOMERS = ["Lanka Tea Exporters", "Ceylon Apparel Group", "Island Rubber Products", "Harbour Coir Mills",
             "Southern Gem Exports", "Blue Ocean Seafoods"]
today = date.today()
demo = DemoProvider()


def promised(ref: str) -> str:
    """the date promised to the customer: most shipments on plan, about 1 in 5 already behind it."""
    idf = identify(ref)
    t = demo.track(idf["ref"], idf["ref_type"], idf["carrier"])
    if not t.eta:
        return (today + timedelta(days=7)).strftime("%d/%m/%Y")
    eta = date.fromisoformat(t.eta)
    d = eta - timedelta(days=random.randint(3, 7)) if random.random() < 0.2 else eta + timedelta(days=random.randint(0, 3))
    return d.strftime("%d/%m/%Y")


rows = []
for i in range(22):
    owner = random.choice(["COSU", "CBHU", "CCLU", "CSNU", "OOLU", "COSU", "CBHU"])
    c = container(owner)
    rows.append([c, random.choice(CUSTOMERS), f"EX{26120000 + i}", promised(c), ""])
rows.append(["COAU6471593630", "Southern Gem Exports", "EX26120030", promised("COAU6471593630"), ""])
a = awb("603")
rows.append([a, "Ceylon Apparel Group", "AF26120001", promised(a), "SriLankan"])
bad = container("COSU")
rows.append([bad[:-1] + str((int(bad[-1]) + 3) % 10), "Island Rubber Products", "EX26120031", "", ""])  # typo
rows.append([container("TGHU"), "Harbour Coir Mills", "EX26120032", "", ""])                            # leased

wb = Workbook()
ws = wb.active
ws.title = "Shipments"
ws.append(["Shipments to track - customer service"])
ws.append([])
ws.append(["Container No", "Customer", "Job No", "Promised ETA", "Carrier"])
for c in ws[3]:
    c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3864")
for r in rows:
    ws.append(r)
for col, w in zip("ABCDE", (18, 26, 14, 14, 12)):
    ws.column_dimensions[col].width = w
wb.save(OUT / "Shipments to track.xlsx")

msg = EmailMessage()
msg["From"] = "logistics@example.com"
msg["To"] = config.CLAIM_FROM
msg["Subject"] = "Where are our containers?"
msg.set_content(
    f"Hi team,\n\nCould you tell us where our two containers are? {rows[0][0]} and {rows[3][0]} - they are for our "
    f"Christmas stock and we need them in the warehouse by {(today + timedelta(days=6)).strftime('%d %B')}.\n"
    f"Also the air shipment {rows[23][0]}, please.\n\nThanks,\nPurchasing, Ceylon Apparel Group\n")
(OUT / "Customer e-mail.eml").write_bytes(bytes(msg))
print("written", OUT)
