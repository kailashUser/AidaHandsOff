r"""
AIDA HandsOff - build the shipment upload template (data/demo/tracking/AIDA shipment upload template.xlsx).

The example rows use SafeCube's sandbox test numbers (ZZZZ...): they are free, never use trial credits, and return
realistic journeys. Promised dates are set from today's sandbox ETAs so the demo always shows two delays, one on-track
shipment, one carrier with no data yet, one typing error and one air waybill. Re-run before a demo:

    .venv\Scripts\python tools\make_upload_template.py
"""
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from openpyxl import Workbook                                     # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side  # noqa: E402
from openpyxl.worksheet.datavalidation import DataValidation       # noqa: E402

from aida import config                                            # noqa: E402,F401  (loads .env)
from aida.tasks.tracking import CARRIER_PREFIX                     # noqa: E402
from aida.tracking_providers import SafeCubeProvider, live_configured  # noqa: E402

OUT = ROOT / "data" / "demo" / "tracking" / "AIDA shipment upload template.xlsx"
HEAD = ["Container No", "Carrier", "Customer", "Customer Email", "Our Ref", "Promised ETA", "Notes"]

# (number, carrier, customer, customer e-mail, our ref, promised ETA = sandbox ETA + days (None = no date), note)
ROWS = [
    ("ZZZZ0000000", "", "Lanka Tea Exporters", "logistics@lankatea-sample.example", "CMB-EXP-24117", -2, "Example: will show DELAYED"),
    ("ZZZZ3000005", "", "Harbour Coir Mills", "shipping@harbourcoir-sample.example", "CMB-EXP-24121", -4, "Example: transhipment, DELAYED"),
    ("ZZZZ1000003", "", "Southern Gem Exports", "exports@southerngem-sample.example", "CMB-EXP-24130", +3, "Example: on track"),
    ("ZZZZ0000002", "", "Blue Ocean Seafoods", "ops@blueocean-sample.example", "CMB-EXP-24133", None, "Example: carrier has no data yet"),
    ("CSNU4384850", "COSCO", "Blue Ocean Seafoods", "ops@blueocean-sample.example", "CMB-EXP-24135", None, "Example: typing error - wrong check digit"),
    ("603-12345675", "SriLankan Cargo", "Lanka Tea Exporters", "logistics@lankatea-sample.example", "CMB-AIR-0081", None, "Example: air waybill"),
]


def sandbox_etas() -> dict:
    if not live_configured():
        return {}
    import os
    p = SafeCubeProvider(os.getenv("AIDA_TRACKING_API_KEY", ""))
    refs = [(r[0], "CONTAINER", None) for r in ROWS if r[0].startswith("ZZZZ")]
    return {k: v.eta for k, v in p.track_many(refs).items() if v.found and v.eta}


def main():
    etas = sandbox_etas()
    wb = Workbook()
    ws = wb.active
    ws.title = "Shipments"
    navy, white = "1F2A44", "FFFFFF"
    thin = Side(style="thin", color="D0D5DD")
    ws.append(HEAD)
    for c in ws[1]:
        c.font = Font(bold=True, color=white)
        c.fill = PatternFill("solid", fgColor=navy)
        c.alignment = Alignment(vertical="center")
    for num, carrier, cust, mail, ref, delta, note in ROWS:
        eta = etas.get(num)
        promised = None
        if delta is not None:
            base = date.fromisoformat(eta) if eta else date.today() + timedelta(days=7)
            promised = base + timedelta(days=delta)
        ws.append([num, carrier, cust, mail, ref, promised, note])
    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        row[5].number_format = "dd-mmm-yyyy"
        for c in row:
            c.border = Border(bottom=thin)
        row[6].font = Font(italic=True, color="667085")
    for col, w in zip("ABCDEFG", (18, 18, 26, 34, 16, 15, 42)):
        ws.column_dimensions[col].width = w
    ws.row_dimensions[1].height = 22
    ws.freeze_panes = "A2"
    carriers = ",".join(sorted(CARRIER_PREFIX))
    dv = DataValidation(type="list", formula1=f'"{carriers}"', allow_blank=True, showErrorMessage=False)
    dv.prompt, dv.promptTitle = "Optional - AIDA finds the carrier from the number prefix.", "Carrier"
    ws.add_data_validation(dv)
    dv.add("B2:B500")

    hw = wb.create_sheet("How to use")
    lines = [
        ("AIDA HandsOff - shipment upload template", True),
        ("", False),
        ("1. Replace the example rows on the 'Shipments' sheet with your shipments (one row per container, B/L or AWB).", False),
        ("2. Only 'Container No' is required. It also accepts B/L numbers (e.g. COSU6301234567) and AWB numbers.", False),
        ("3. Carrier is optional - AIDA reads it from the number prefix (COSU = COSCO, MSKU = Maersk, ...). "
         "Fill it for leased containers (TGHU, TCNU, ...).", False),
        ("4. Customer + Promised ETA let AIDA flag delays against what you promised the customer - AIDA writes each customer a status e-mail for all their shipments.", False),
        ("   Customer Email is where the customer e-mail goes (several addresses: separate with ;). It fills the To line of the "
         "Outlook draft - a person still checks it and presses Send.", False),
        ("5. Our Ref is your job / file number - it is shown in the report. Notes are ignored by AIDA.", False),
        ("6. Upload the file on the Shipment tracking page, choose Live (SafeCube API) or Demo data, and press Track.", False),
        ("", False),
        ("What AIDA does with it", True),
        ("- Checks every number (ISO 6346 check digit, AWB check) and finds the carrier.", False),
        ("- Tracks each shipment through the official SafeCube tracking API (no website scraping).", False),
        ("- Compares the ETA with the promised date and with the last check: delayed, ETA changed, arrived, not found.", False),
        ("- Claude writes the Teams update and one status e-mail per customer (delays first); a person approves, then opens each "
         "e-mail in Outlook as a ready draft and presses Send. AIDA never sends e-mail itself.", False),
        ("", False),
        ("Credits", True),
        ("- Each real shipment uses 1 trial credit the first time it is tracked; re-checks in the same period are free.", False),
        ("- Example numbers starting ZZZZ are SafeCube test numbers: free, simulated journeys. Delete them for real use.", False),
        ("", False),
        ("Personal data", True),
        ("- Use company names and the customer's shared business mailbox (e.g. logistics@company.com), not personal "
         "names, phone numbers or private e-mail addresses (PDPA). E-mail addresses are never sent to Claude.", False),
    ]
    for t, bold in lines:
        hw.append([t])
        hw.cell(hw.max_row, 1).font = Font(bold=bold, size=13 if bold and hw.max_row == 1 else 11, color=navy if bold else "101828")
    hw.column_dimensions["A"].width = 120
    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print("written:", OUT, "| sandbox ETAs used:", etas)


if __name__ == "__main__":
    main()
