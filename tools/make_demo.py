"""
Demo copy of a COSCO principal freight charge list with a few planted differences.

The real NORTHERN PRACTISE 051E files agree 100% with Logix, which is the right answer but a quiet demo.
This writes a COPY (the original is not touched) to data/demo/ with:
    4 Karachi BLs   OFT + USD 150 each       -> FREIGHT_DIFF, one pattern (same port, same amount)
    1 BL            OFT line recoded to BAF  -> NO_OFT
    1 BL            40F count + 1            -> CONTAINER_DIFF
    1 BL            block removed            -> MISSING_IN_PRINCIPAL
    1 BL            number changed           -> MISSING_IN_PRINCIPAL (old number) + MISSING_IN_LOGIX (new number)

    python tools/make_demo.py "C:/.../NORTHERN PRACTISE 051E - I.xlsx"
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from openpyxl import load_workbook  # noqa: E402

from aida import config  # noqa: E402


def blocks(ws):
    """[(bl_row, bl_cell, [charge rows])]"""
    out, cur = [], None
    for row in ws.iter_rows():
        first = str(row[0].value or "").strip().upper()
        vals = [c for c in row if c.value not in (None, "")]
        if first.startswith("B/L NO"):
            cur = (row[0].row, vals[1], [])
            out.append(cur)
        elif first.startswith(("PREPAID", "COLLECTION")):
            cur = None
        elif cur and not first.startswith("REMARKS") and vals:
            cur[2].append(row)
    return out


def code_cell(row, code):
    return next((c for c in row if str(c.value or "").strip() == code), None)


def main(src: str):
    src = Path(src)
    out_dir = config.DATA / "demo"
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{src.stem} - DEMO{src.suffix}"
    shutil.copyfile(src, dst)
    wb = load_workbook(dst)
    ws = wb.active
    bs = blocks(ws)
    changed = []

    def oft_row(b):
        return next((r for r in b[2] if code_cell(r, "OFT")), None)

    karachi = [b for b in bs if oft_row(b) and str(oft_row(b)[0].value or "").strip().lower() == "karachi"]
    for b in karachi[:4]:
        r = oft_row(b)
        amt = [c for c in r if c.value not in (None, "")][-1]
        amt.value = float(str(amt.value).replace(",", "")) + 150
        changed.append(f"{b[1].value}: OFT +150")

    rest = [b for b in bs if b not in karachi[:4] and oft_row(b)]
    b = rest[1]
    code_cell(oft_row(b), "OFT").value = "BAF"
    changed.append(f"{b[1].value}: OFT recoded to BAF")

    b = rest[3]  # 40F count + 1 on every charge line of the BL (counts sit before the charge code)
    for r in b[2]:
        vals = [c for c in r if c.value not in (None, "")]
        idx = next(i for i, c in enumerate(vals) if str(c.value).strip() in ("P", "C"))
        c40 = vals[idx - 3]
        c40.value = str(int(str(c40.value)) + 1)
    changed.append(f"{b[1].value}: 40F + 1")

    b = rest[5]  # remove the block
    removed = b[1].value
    for r in [ws[b[0]], ws[b[0] + 1], *b[2]]:
        for c in r:
            if type(c).__name__ != "MergedCell":
                c.value = None
    changed.append(f"{removed}: removed")

    b = rest[7]
    old = str(b[1].value)
    b[1].value = str(int(old) + 7)
    changed.append(f"{old}: renumbered to {b[1].value}")

    wb.save(dst)
    print("written", dst)
    print("\n".join(changed))




# ----------------------------------------------------------------------------- AI demo files
def alt_layout(src_export: str):
    """the export freight list re-laid-out as a different system would print it (other columns, codes, container
    text), so the rules do not recognise it and Claude has to read it. Amounts are unchanged."""
    from openpyxl import Workbook
    from aida.tasks.commission import read_principal
    pr = read_principal(src_export)
    wb = Workbook()
    ws = wb.active
    ws.title = "Freight"
    ws.append(["Shipping line freight manifest - outbound"])
    ws.append(["Port of loading: Colombo (LKCMB)   Vessel/Voy: NORTHERN PRACTISE / 051E   Sailed: 01-Nov-2026"])
    ws.append([])
    ws.append(["Bill of Lading", "Equipment", "Charge", "Description", "Pay term", "Ccy", "Amount"])
    total = 0.0
    names = {"OFT": ("BAS", "Basic ocean freight")}
    for b in pr["bls"].values():
        eq = ", ".join(f"{n}x{s}" for n, s in ((b["c20"], "20GP"), (b["c40"], "40HC"), (b["c45"], "45HC")) if n)
        for c in b["charges"]:
            code, desc = names.get(c["code"], (c["code"], c["code"]))
            ws.append(["COSU" + b["key"], eq, code, desc, "Prepaid" if c["pc"] == "P" else "Collect", c["currency"], c["amount"]])
            total += c["amount"]
        ws.append(["COSU" + b["key"], eq, "DOC", "Documentation fee", "Prepaid", "USD", 45])
        total += 45
    ws.append(["", "", "", "", "", "Total", round(total, 2)])
    dst = config.DATA / "demo" / "ai" / "Outbound freight manifest - new layout.xlsx"
    dst.parent.mkdir(parents=True, exist_ok=True)
    wb.save(dst)
    print("written", dst)


def reply_email():
    """COSCO's reply to the planted-differences e-mail (demo text)."""
    from email.message import EmailMessage
    msg = EmailMessage()
    msg["From"] = "commission.desk@example.com"
    msg["To"] = config.CLAIM_FROM
    msg["Subject"] = "RE: Commission reconciliation - NORTHERN PRACTISE 051E - freight differences"
    msg["Date"] = "Mon, 07 Dec 2026 10:12:00 +0800"
    msg.set_content(
        "Dear Finance Team,\n\n"
        "Thank you for your reconciliation of NORTHERN PRACTISE 051E import.\n\n"
        "1. BL 6470075650 and BL 6470196230 were left out of the freight charge list because of a manifest "
        "amendment. We have added them back; the commission will be included in the December settlement.\n"
        "2. BL 6469932080: the ocean freight of USD 200 was booked under BAF by mistake. Corrected to OFT.\n"
        "3. The four Karachi BLs (6469994051, 6470349930, 6470608130, 6471087650): our OFT includes a USD 150 "
        "surcharge. We are checking with the trade team whether it is commissionable - please send us the "
        "freight invoices for these BLs.\n\n"
        "Best regards,\nCommission Desk\n")
    dst = config.DATA / "demo" / "ai" / "RE Commission reconciliation NORTHERN PRACTISE 051E.eml"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(bytes(msg))
    print("written", dst)


if __name__ == "__main__":
    # python tools/make_demo.py "<...>/NORTHERN PRACTISE 051E - I.xlsx" ["<...>/NORTHERN PRACTISE 051E - E.xlsx"]
    main(sys.argv[1])
    if len(sys.argv) > 2:
        alt_layout(sys.argv[2])
    reply_email()
