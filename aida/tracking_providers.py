"""
AIDA HandsOff - where tracking data comes from.

Only official tracking APIs are allowed (no website scraping, no CAPTCHA bypass - see docs/PLAN.md). Each provider
turns one shipment reference into a TrackResult. Pick one with AIDA_TRACKING_PROVIDER in .env:

    demo        simulated data for the demo - every screen and file says "DEMO DATA"   (default)
    safecube    SafeCube (Sinay) container tracking API - 180+ ocean carriers, DCSA event codes.
                Key in AIDA_TRACKING_API_KEY. 1 credit per new shipment per billing period; repeats are free.

A new provider is one class with a `track()` method; nothing else in AIDA changes.
"""
import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta


@dataclass
class TrackResult:
    ref: str
    ref_type: str                    # CONTAINER | BL | AWB
    carrier: str | None
    found: bool
    status: str | None = None        # plain status, e.g. "Loaded on vessel"
    stage: int = 0                   # 0 not started .. 6 delivered (for sorting and progress bars)
    location: str | None = None
    vessel: str | None = None
    voyage: str | None = None
    pol: str | None = None
    pod: str | None = None
    etd: str | None = None           # ISO dates
    eta: str | None = None
    ata: str | None = None
    last_event_date: str | None = None
    events: list = field(default_factory=list)   # [{date, location, event}]
    source: str = ""
    error: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


class TrackingError(Exception):
    pass


class Provider:
    name = "base"
    is_demo = False

    def track(self, ref: str, ref_type: str, carrier: str | None) -> TrackResult:
        raise NotImplementedError

    def track_many(self, refs: list[tuple]) -> dict:
        """[(ref, ref_type, carrier)] -> {ref: TrackResult}. Providers that can work in parallel override this."""
        return {r[0]: self.track(*r) for r in refs}


# ----------------------------------------------------------------------------- demo (simulated)
STAGES = ["Booking confirmed", "Gate in at origin", "Loaded on vessel", "Departed origin", "Transhipment",
          "Arrived at destination", "Discharged / delivered"]
LANES = [  # (pol, pod, via, vessel, transit days)
    ("Colombo", "Shanghai", "Singapore", "COSCO SHIPPING ARIES", 18),
    ("Colombo", "Rotterdam", None, "CSCL MERCURY", 24),
    ("Mundra", "Colombo", None, "NORTHERN PRACTISE", 6),
    ("Karachi", "Colombo", None, "NORTHERN PRACTISE", 5),
    ("Colombo", "Busan", "Port Kelang", "COSCO HOPE", 16),
    ("Colombo", "Jebel Ali", None, "OOCL TOKYO", 9),
    ("Nhava Sheva", "Colombo", None, "XIN YA ZHOU", 4),
    ("Colombo", "Melbourne", "Singapore", "COSCO PRIDE", 21),
]


AIR_LANES = [("Colombo (CMB)", "London (LHR)", None, "UL503", 1), ("Colombo (CMB)", "Dubai (DXB)", None, "EK651", 1),
             ("Colombo (CMB)", "Frankfurt (FRA)", "Doha (DOH)", "QR663", 2)]


def _h(s: str, salt: str = "") -> int:
    return int(hashlib.sha256((salt + s).encode()).hexdigest()[:8], 16)


class DemoProvider(Provider):
    """Same reference -> same journey, so runs are repeatable. `day` moves the clock forward ("simulate tomorrow"):
    shipments progress and some ETAs slip, which is what change detection and the Teams alert are for."""
    name = "demo"
    is_demo = True

    def __init__(self, today: date | None = None, day: int = 0):
        self.today = (today or date.today()) + timedelta(days=day)
        self.day = day

    def track(self, ref, ref_type, carrier):
        h = _h(ref)
        if h % 23 == 0:
            return TrackResult(ref, ref_type, carrier, False, source="DEMO DATA",
                               error="Not found at the carrier - check the number")
        if ref_type == "AWB":
            pol, pod, via, vessel, transit = AIR_LANES[h % len(AIR_LANES)]
        else:
            pol, pod, via, vessel, transit = LANES[h % len(LANES)]
        etd = self.today - timedelta(days=self.day) + timedelta(days=(h >> 4) % 22 - 12)  # fixed per ref
        eta = etd + timedelta(days=transit)
        # delays: ~1 in 5 shipments slip; some slip again on the next simulated day
        slip = 0
        if _h(ref, "d") % 5 == 0:
            slip += 2 + _h(ref, "d2") % 4
        if self.day >= 1 and _h(ref, "n") % 6 == 0:
            slip += 1 + _h(ref, "n2") % 3
        eta = eta + timedelta(days=slip)
        events = [{"date": (etd - timedelta(days=4)).isoformat(), "location": pol, "event": STAGES[0]},
                  {"date": (etd - timedelta(days=2)).isoformat(), "location": pol, "event": STAGES[1]},
                  {"date": (etd - timedelta(days=1)).isoformat(), "location": pol, "event": STAGES[2]},
                  {"date": etd.isoformat(), "location": pol, "event": STAGES[3]}]
        if via:
            ts = etd + timedelta(days=transit // 2)
            events.append({"date": ts.isoformat(), "location": via, "event": STAGES[4]})
        events.append({"date": eta.isoformat(), "location": pod, "event": STAGES[5]})
        events.append({"date": (eta + timedelta(days=1)).isoformat(), "location": pod, "event": STAGES[6]})
        done = [e for e in events if e["date"] <= self.today.isoformat()]
        last = done[-1] if done else None
        stage = STAGES.index(last["event"]) if last else 0
        location = last["location"] if last else pol
        if last and last["event"] in (STAGES[3], STAGES[4]) and last["location"] == pol:
            location = f"In transit - {vessel}"
        return TrackResult(
            ref=ref, ref_type=ref_type, carrier=carrier or "COSCO", found=True,
            status=last["event"] if last else "Booking confirmed", stage=stage, location=location,
            vessel=vessel, voyage=None if ref_type == "AWB" else f"{(h % 900) + 100:03d}{'E' if h % 2 else 'W'}",
            pol=pol, pod=pod,
            etd=etd.isoformat(), eta=eta.isoformat(), ata=eta.isoformat() if stage >= 5 else None,
            last_event_date=last["date"] if last else None, events=events, source="DEMO DATA")


# ----------------------------------------------------------------------------- SafeCube (Sinay) - live
# AIDA's carrier names -> SCAC (SafeCube's "sealine"). Sending it is optional but makes the lookup faster and surer.
CARRIER_SCAC = {"COSCO": "COSU", "OOCL": "OOLU", "Maersk": "MAEU", "MSC": "MSCU", "CMA CGM": "CMDU",
                "Hapag-Lloyd": "HLCU", "ONE": "ONEY", "Evergreen": "EGLV", "Yang Ming": "YMLU", "Wan Hai": "WHLC",
                "HMM": "HDMU", "ZIM": "ZIMU"}
SCAC_CARRIER = {v: k for k, v in CARRIER_SCAC.items()}
# DCSA-style status codes -> (plain words, AIDA stage 0..6)
SC_STATUS = {
    "CEP": ("Empty released to shipper", 0), "CPS": ("Container picked up", 0),
    "CGI": ("Gate in at origin", 1), "CLL": ("Loaded on vessel", 2), "VDL": ("Departed origin", 3),
    "VAT": ("Arrived at transhipment port", 4), "CDT": ("Discharged at transhipment port", 4),
    "TSD": ("At transhipment port", 4), "CLT": ("Loaded at transhipment port", 4),
    "VDT": ("Departed transhipment port", 4), "VAD": ("Arrived at destination", 5),
    "CDD": ("Discharged at destination", 6), "CGO": ("Gate out for delivery", 6), "CDC": ("Delivered", 6),
    "CER": ("Empty returned", 6),
}
SC_ERRORS = {  # SafeCube message -> words for the person
    "UNABLE_TO_FIND_SHIPMENT": "Not found at the carrier - check the number",
    "WRONG_NUMBER": "Number format not accepted by the carrier",
    "AUTO_CANT_DETECT_SEALINE": "Carrier could not be detected - add the carrier",
    "AUTO_CANT_FIND_INFO": "No information found for this number",
    "SEALINE_NOT_SUPPORTED": "This carrier is not covered by the tracking API - use Open at carrier",
    "SEALINE_HASNT_PROVIDE_INFO": "Carrier has not published information yet - try again later",
    "SEALINE_UNDER_MAINTENANCE": "Carrier system under maintenance - try again later",
    "SEALINE_TEMPORARY_DISABLED": "Carrier temporarily unavailable - try again later",
    "SEALINE_NO_RESPONSE": "Carrier did not respond - try again later",
    "SEALINE_CANCELED_SHIPMENT": "Carrier reports the shipment as cancelled",
    "NO_CREDITS_LEFT": "Tracking API credits used up",
}


def _d(iso: str | None) -> str | None:
    return iso[:10] if iso else None   # local date at the place of the event


class SafeCubeProvider(Provider):
    name = "safecube"
    is_demo = False
    BASE = "https://api.sinay.ai/container-tracking/api/v2"
    MIN_GAP = 1.1          # API limit: 10 requests per 10 seconds per key

    def __init__(self, key: str):
        if not key:
            raise TrackingError("AIDA_TRACKING_API_KEY is not set in .env")
        self.key = key
        self.today = date.today()
        self._lock = threading.Lock()
        self._last = 0.0

    # -- http
    def _get(self, path: str, **q):
        url = self.BASE + path + ("?" + urllib.parse.urlencode({k: v for k, v in q.items() if v is not None}) if q else "")
        req = urllib.request.Request(url, headers={"API_KEY": self.key, "Accept": "application/json",
                                                   "User-Agent": "AIDA-HandsOff/1.0"})
        for attempt in range(3):
            with self._lock:                       # space requests out to respect the rate limit
                wait = self._last + self.MIN_GAP - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                self._last = time.monotonic()
            try:
                with urllib.request.urlopen(req, timeout=90) as r:
                    return r.status, json.loads(r.read() or b"null")
            except urllib.error.HTTPError as e:
                body = e.read()
                try:
                    j = json.loads(body)
                except Exception:
                    j = {"message": body[:200].decode(errors="replace")}
                if e.code == 429 and attempt < 2:
                    time.sleep(3 * (attempt + 1))
                    continue
                return e.code, j
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 2:
                    time.sleep(2)
                    continue
                return 0, {"message": f"Tracking API not reachable: {e}"}
        return 0, {"message": "Tracking API not reachable"}

    def credits(self) -> dict | None:
        """Free call: credits left in the current period."""
        st, j = self._get("/consumption/current-period")
        return j if st == 200 and isinstance(j, dict) else None

    # -- tracking
    def track(self, ref, ref_type, carrier):
        sandbox = ref.startswith("ZZZZ")
        scac = None if sandbox else CARRIER_SCAC.get(carrier or "")
        st_type = {"CONTAINER": "CT", "BL": "BL"}.get(ref_type)
        st, j = self._get("/shipment", shipmentNumber=ref, shipmentType=st_type, sealine=scac, route="true", ais="true")
        if st in (401, 403) and isinstance(j, dict) and j.get("errorCode") in (4001, 4003):
            raise TrackingError("SafeCube rejected the API key - check AIDA_TRACKING_API_KEY")
        if st != 200 or not isinstance(j, dict) or "metadata" not in j:
            msg = (j or {}).get("message") if isinstance(j, dict) else None
            words = SC_ERRORS.get(str(msg), msg or f"Tracking API error {st}")
            if msg == "NO_CREDITS_LEFT":
                raise TrackingError(words)
            return TrackResult(ref, ref_type, carrier, False, source="SafeCube API", error=words)
        return self._map(ref, ref_type, carrier, j)

    def track_many(self, refs):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(4) as ex:          # the lock above still keeps us inside 10 requests / 10 s
            futs = {r[0]: ex.submit(self.track, *r) for r in refs}
            out = {}
            for ref, f in futs.items():
                try:
                    out[ref] = f.result()
                except TrackingError:
                    raise
                except Exception as e:  # one bad answer must not stop the whole check
                    r = next(x for x in refs if x[0] == ref)
                    out[ref] = TrackResult(ref, r[1], r[2], False, source="SafeCube API", error=f"{type(e).__name__}: {e}")
            return out

    def _map(self, ref, ref_type, carrier, j) -> TrackResult:
        md, route = j.get("metadata") or {}, j.get("route") or {}
        conts = j.get("containers") or []
        events_raw = [e for c in conts[:1] for e in (c.get("events") or [])]   # BL: first container's journey
        events_raw.sort(key=lambda e: e.get("date") or "")
        done = [e for e in events_raw if e.get("isActual")]
        last = done[-1] if done else None
        nxt = next((e for e in events_raw if not e.get("isActual")), None)
        text, stage = SC_STATUS.get((last or {}).get("status"), ((last or {}).get("description"), None))
        if stage is None:
            stage = {"PLANNED": 0, "IN_TRANSIT": 3, "DELIVERED": 6}.get(md.get("shippingStatus"), 0)
        loc = ((last or {}).get("location") or {}).get("name")
        # vessel now: the one carrying it next if at sea, else the last one that did
        ves_ev = (nxt if nxt and nxt.get("vessel") and stage in (3, 4) else None) or \
            next((e for e in reversed(done) if e.get("vessel")), None) or \
            next((e for e in events_raw if e.get("vessel")), None)
        vessel = ((ves_ev or {}).get("vessel") or {}).get("name")
        voyage = (ves_ev or {}).get("voyage")
        if stage in (3, 4) and last and last.get("eventCode") == "DEPA":
            loc = f"At sea - {vessel}" if vessel else "At sea"
        pol, pod = route.get("pol") or {}, route.get("pod") or {}
        eta = _d(pod.get("predictiveEta") or pod.get("date"))
        sc = md.get("sealine")
        return TrackResult(
            ref=ref, ref_type=ref_type,
            carrier=SCAC_CARRIER.get(sc) or md.get("sealineName") or carrier, found=True,
            status=text or (md.get("shippingStatus") or "").replace("_", " ").capitalize() or None,
            stage=stage, location=loc, vessel=vessel, voyage=voyage,
            pol=(pol.get("location") or {}).get("name"), pod=(pod.get("location") or {}).get("name"),
            etd=_d(pol.get("date")), eta=eta, ata=eta if pod.get("actual") else None,
            last_event_date=_d((last or {}).get("date")),
            events=[{"date": _d(e.get("date")), "location": (e.get("location") or {}).get("name"),
                     "event": SC_STATUS.get(e.get("status"), (e.get("description"),))[0] or e.get("description"),
                     "actual": bool(e.get("isActual"))} for e in events_raw],
            source="SafeCube API" + (" (sandbox test number)" if ref.startswith("ZZZZ") else ""))


# ----------------------------------------------------------------------------- choose
def live_configured() -> bool:
    return os.getenv("AIDA_TRACKING_PROVIDER", "demo").lower() == "safecube" and bool(os.getenv("AIDA_TRACKING_API_KEY"))


def get_provider(day: int = 0, source: str | None = None) -> Provider:
    """source: "demo" forces demo data (e.g. for judging if the API is down); "live" or None uses the .env setting."""
    name = os.getenv("AIDA_TRACKING_PROVIDER", "demo").lower()
    if source == "demo" or name == "demo":
        return DemoProvider(day=day)
    if name == "safecube":
        return SafeCubeProvider(os.getenv("AIDA_TRACKING_API_KEY", ""))
    raise TrackingError(f"Tracking provider '{name}' is not set up - use AIDA_TRACKING_PROVIDER=demo or safecube.")
