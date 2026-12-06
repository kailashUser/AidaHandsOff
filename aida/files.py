"""
AIDA HandsOff - read received files.

    read_table(path)                    Excel / CSV -> DataFrame; finds the header row under any title lines
    map_columns(df, SYNONYMS)           rename the columns we know ("B/L No.", "BL NUMBER" -> bl_no)
    pdf_text(path, max_pages)           text of a PDF (used to classify a file; Claude reads the PDF itself)
"""
import re
from pathlib import Path

import pandas as pd

TABLE_EXT = {".xlsx", ".xlsm", ".xls", ".csv"}
PDF_EXT = {".pdf"}
IMAGE_EXT = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def norm(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _raw(path: Path, sheet=0) -> pd.DataFrame:
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, header=None, dtype=str, keep_default_na=False)
    return pd.read_excel(path, header=None, dtype=str, sheet_name=sheet).fillna("")


def read_table(path, known_words: set[str] | None = None, max_scan: int = 25) -> pd.DataFrame:
    """the first row that looks like a header (most cells matching known column words) becomes the header."""
    path = Path(path)
    raw = _raw(path)
    known = {norm(w) for w in (known_words or set())}
    best, best_score = 0, -1
    for i in range(min(max_scan, len(raw))):
        cells = [norm(c) for c in raw.iloc[i] if str(c).strip()]
        if not cells:
            continue
        score = sum(1 for c in cells if c in known) if known else len(cells)
        if score > best_score:
            best, best_score = i, score
    df = raw.iloc[best + 1:].copy()
    df.columns = [str(c).strip() or f"col{j}" for j, c in enumerate(raw.iloc[best])]
    df = df[[c for c in df.columns if not c.startswith("col") or df[c].astype(str).str.strip().any()]]
    df = df[df.apply(lambda r: any(str(v).strip() for v in r), axis=1)]  # drop empty rows
    return df.reset_index(drop=True)


def map_columns(df: pd.DataFrame, synonyms: dict[str, list[str]]) -> tuple[pd.DataFrame, list[str]]:
    """rename known columns to our field names; returns (frame, fields not found)."""
    key = (lambda s: norm(str(s).replace("%", " pct")))  # "Commission %" must not match "Commission"
    lookup = {key(s): field for field, words in synonyms.items() for s in [field, *words]}
    rename = {}
    for c in df.columns:
        f = lookup.get(key(c))
        if f and f not in rename.values():
            rename[c] = f
    out = df.rename(columns=rename)
    return out, [f for f in synonyms if f not in out.columns]


def all_synonym_words(synonyms: dict[str, list[str]]) -> set[str]:
    return {w for f, ws in synonyms.items() for w in [f, *ws]}


def pdf_text(path, max_pages: int = 3) -> str:
    from pypdf import PdfReader
    try:
        r = PdfReader(str(path))
        return "\n".join((p.extract_text() or "") for p in r.pages[:max_pages])
    except Exception:
        return ""


def to_float(v) -> float | None:
    s = str(v if v is not None else "").strip().replace(",", "")
    if s in ("", "-", "nan", "None"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()").replace("USD", "").replace("$", "").replace("%", "").strip()
    try:
        x = float(s)
    except ValueError:
        return None
    return -x if neg else x


def to_date(v) -> str | None:
    """ISO date (YYYY-MM-DD) or None. Day-first, as written in Sri Lanka / Singapore."""
    s = str(v if v is not None else "").strip()
    if not s or s.lower() in ("nan", "none", "nat", "-"):
        return None
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}", s):
            return pd.Timestamp(s[:10]).date().isoformat()
        d = pd.to_datetime(s, dayfirst=True, errors="coerce")
        return None if pd.isna(d) else d.date().isoformat()
    except (ValueError, OverflowError):
        return None
