"""Pull checkable entities out of free text.

Everything here is regex and parsing: fast, deterministic, no network.
"""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

from scamchecker.core.models import Entity, EntityKind

# ---------------------------------------------------------------------------
# Normalisation
# ---------------------------------------------------------------------------

_DEFANG = [
    (re.compile(r"hxxp", re.I), "http"),
    (re.compile(r"\[\s*\.\s*\]|\(\s*\.\s*\)|\{\s*\.\s*\}|\[dot\]|\(dot\)", re.I), "."),
    (re.compile(r"\[\s*:\s*\]"), ":"),
    (re.compile(r"\[\s*/\s*\]"), "/"),
]


def refang(text: str) -> str:
    """Undo common URL defanging such as hxxp://evil[.]com."""
    for pat, rep in _DEFANG:
        text = pat.sub(rep, text)
    return text


def normalise_text(text: str) -> str:
    """NFKC-normalise (folds full-width and some lookalike characters) and refang."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("​", "").replace("‌", "").replace("‍", "")
    return refang(text)


# ---------------------------------------------------------------------------
# URLs
# ---------------------------------------------------------------------------

_TLDS = (
    "com|in|co\\.in|org|net|info|xyz|top|online|site|live|app|io|me|ly|gl|cc|tk|ml|ga|cf|gq|"
    "club|vip|shop|store|link|click|icu|buzz|work|fun|pw|ws|biz|us|co|gov\\.in|nic\\.in|"
    "bank\\.in|org\\.in|net\\.in|ai|dev|page|pro|to|gd|tv|lat|support|help|services|cyou|sbs|cfd"
)
_URL_RE = re.compile(
    r"(?P<url>"
    r"(?:https?://|www\.)[^\s<>\"'()\[\]{}]+"  # explicit scheme or www.
    r"|"
    r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?/[^\s<>\"'()\[\]{}]*"  # bare IP with a path
    r"|"
    r"(?<![@\w.-])(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+(?:" + _TLDS + r")"
    r"(?![\w-])(?:/[^\s<>\"'()\[\]{}]*)?"
    r")",
    re.I,
)

SHORTENER_DOMAINS = frozenset(
    {
        "bit.ly",
        "tinyurl.com",
        "t.ly",
        "goo.gl",
        "is.gd",
        "cutt.ly",
        "rb.gy",
        "ow.ly",
        "shorturl.at",
        "tiny.cc",
        "rebrand.ly",
        "s.id",
        "v.gd",
        "bitly.com",
        "t.co",
        "short.gy",
        "shrtco.de",
        "tinu.be",
        "bl.ink",
        "lnkd.in",
        "qr.ae",
        "surl.li",
        "u.to",
        "clck.ru",
        "wa.link",
        "linktr.ee",
    }
)


def _clean_url(raw: str) -> str:
    return raw.rstrip(".,;:!?)'\"")


def normalise_url(raw: str) -> str:
    url = _clean_url(raw)
    if not re.match(r"https?://", url, re.I):
        url = "http://" + url
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    rest = url[len(parts.scheme) + 3 + len(parts.netloc) :]
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme.lower()}://{host}{port}{rest}"


def url_host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def registered_domain(host: str) -> str:
    """Rough eTLD+1 without a public-suffix list (good enough for lookalike checks)."""
    labels = host.lower().strip(".").split(".")
    if len(labels) >= 3 and labels[-2] in {"co", "gov", "nic", "org", "net", "bank", "ac", "edu"}:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


# ---------------------------------------------------------------------------
# UPI IDs and e-mail
# ---------------------------------------------------------------------------

# Handles of the main UPI apps and banks. Unknown handles without a dot are still UPI IDs.
KNOWN_UPI_HANDLES = frozenset(
    {
        "ybl",
        "ibl",
        "axl",
        "okaxis",
        "okhdfcbank",
        "okicici",
        "oksbi",
        "paytm",
        "ptyes",
        "ptaxis",
        "pthdfc",
        "ptsbi",
        "upi",
        "apl",
        "yapl",
        "rapl",
        "abfspay",
        "axisbank",
        "icici",
        "hdfcbank",
        "sbi",
        "kotak",
        "barodampay",
        "pnb",
        "aubank",
        "idfcbank",
        "indus",
        "fbl",
        "federal",
        "jupiteraxis",
        "slice",
        "freecharge",
        "airtel",
        "jio",
        "waaxis",
        "wahdfcbank",
        "wasbi",
        "waicici",
        "naviaxis",
        "superyes",
        "kbl",
        "cnrb",
        "boi",
        "unionbank",
        "ikwik",
        "mbk",
        "timecosmos",
        "yesbank",
        "yesbankltd",
        "dbs",
    }
)
_AT_RE = re.compile(
    r"(?<![\w.\-])([a-zA-Z0-9][a-zA-Z0-9.\-_]{1,255})@([a-zA-Z][a-zA-Z0-9.\-]{1,63})"
)


# ---------------------------------------------------------------------------
# Phones
# ---------------------------------------------------------------------------

_PHONE_RE = re.compile(
    r"(?<![\w+])"
    r"(?:(?:\+|00)\s?91[\s\-]?|91[\s\-]|0)?"
    r"([6-9]\d{4}[\s\-]?\d{5}|[6-9]\d{2}[\s\-]?\d{3}[\s\-]?\d{4}|[6-9]\d{9})"
    r"(?![\d])"
)
_PHONE_PLUS91_COMPACT = re.compile(r"(?<![\w+])(?:\+?91)([6-9]\d{9})(?!\d)")
_TOLLFREE_RE = re.compile(r"(?<!\d)(1800[\s\-]?\d{3}[\s\-]?\d{3,4})(?!\d)")


# ---------------------------------------------------------------------------
# SEBI registration numbers
# ---------------------------------------------------------------------------

# INA = investment adviser, INH = research analyst, INZ = stock broker,
# INP = portfolio manager. All are "IN" + letter + 9 digits.
_SEBI_RE = re.compile(r"(?<![A-Za-z0-9])(IN[AHZP])[\s\-]?(\d{9})(?!\d)", re.I)


# ---------------------------------------------------------------------------
# Amounts and return claims
# ---------------------------------------------------------------------------

_NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_UNIT = r"\s*(?:lakh|lakhs|lac|lacs|l|crore|crores|cr|k|thousand|hazaar|hazar|हज़ार|हजार|लाख|करोड़)?(?![a-zA-Z])"
_AMOUNT_RE = re.compile(
    r"(?:(?:₹|rs\.?|inr|rupees?)\s*(?P<a>" + _NUM + r")(?P<u1>" + _UNIT + r"))"
    r"|(?:(?P<b>" + _NUM + r")(?P<u2>" + _UNIT + r")\s*(?:rs\.?|rupees?|rupaye|रुपये|₹|/-))",
    re.I,
)
_MULT = {
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "l": 100_000,
    "लाख": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
    "cr": 10_000_000,
    "करोड़": 10_000_000,
    "k": 1_000,
    "thousand": 1_000,
    "hazaar": 1_000,
    "hazar": 1_000,
    "हज़ार": 1_000,
    "हजार": 1_000,
}

_PERIOD = (
    r"(?:daily|per\s+day|a\s+day|every\s+day|yesterday|today|in\s+a\s+day|weekly|per\s+week|a\s+week|monthly|per\s+month|"
    r"a\s+month|every\s+month|this\s+month|this\s+week|har\s+mahine|हर\s*महीने|महीने|p\.?m\.?|per\s+annum|p\.?a\.?|yearly|annual(?:ly)?|"
    r"in\s+\d+\s+(?:days?|weeks?|months?)|roz|rozana|mahina|mahine|har\s+mahine|प्रति\s*माह|रोज़?)"
)
_RETURN_RE = re.compile(
    r"(?P<pct>\d{1,4}(?:\.\d+)?)\s*%\s*"
    r"(?:(?:guaranteed|assured|fixed|sure(?:shot)?|pakka|minimum)\s+)?"
    r"(?:(?:returns?|profits?|income|gains?|interest|munafa|return)\s*)?"
    r"(?P<period>" + _PERIOD + r")?"
    r"(?:\s*(?:returns?|profits?|income|gains?|munafa|रिटर्न|मुनाफा))?",
    re.I,
)
_RETURN_WORDS = re.compile(
    r"\b(?:returns?|profits?|income|gains?|munafa|earn|guaranteed|assured)\b|रिटर्न|मुनाफा|मुनाफ़ा",
    re.I,
)
_MULTIPLIER_RE = re.compile(
    r"\b(?:double|triple|2x|3x|5x|10x|दोगुना|doguna|double\s+karo)\b"
    r"(?:\s+(?:your|apna|apne))?(?:\s+(?:money|paisa|paise|investment|capital|amount))?",
    re.I,
)


# ---------------------------------------------------------------------------
# App names
# ---------------------------------------------------------------------------

# Remote-access and screen-sharing apps abused in KYC and refund scams, plus
# generic "download X app" phrasing. Loan-app names come from the RBI list in Stage 2.
KNOWN_APPS = (
    "AnyDesk",
    "TeamViewer",
    "QuickSupport",
    "TeamViewer QuickSupport",
    "RustDesk",
    "AirDroid",
    "AirDroid Cast",
    "Splashtop",
    "Remote Desktop",
    "Chrome Remote Desktop",
    "UltraViewer",
    "Zoho Assist",
    "ScreenShare",
    "Screen Share",
    "SMS Forwarder",
)
_KNOWN_APP_RE = re.compile(
    r"\b(" + "|".join(re.escape(a) for a in sorted(KNOWN_APPS, key=len, reverse=True)) + r")\b",
    re.I,
)
_APP_PHRASE_RE = re.compile(
    r"\b(?i:download|install|use|open)\s+(?i:the\s+|our\s+|this\s+)?"
    r"([A-Z][\w\-]*(?:\s+[A-Z][\w\-]*){0,2})\s+(?:app|application|apk)\b"
)
_APP_STOPWORDS = {"The", "This", "Our", "Your", "Any", "That", "Official", "New", "Mobile"}


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _phone_entities(text: str) -> list[Entity]:
    out: list[Entity] = []
    seen: set[str] = set()
    for m in _PHONE_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(1))
        if len(digits) != 10:
            continue
        value = "+91" + digits
        if value not in seen:
            seen.add(value)
            out.append(Entity(kind=EntityKind.PHONE, value=value, raw=m.group(0).strip()))
    for m in _PHONE_PLUS91_COMPACT.finditer(text):
        value = "+91" + m.group(1)
        if value not in seen:
            seen.add(value)
            out.append(Entity(kind=EntityKind.PHONE, value=value, raw=m.group(0)))
    for m in _TOLLFREE_RE.finditer(text):
        value = re.sub(r"\D", "", m.group(1))
        if value not in seen:
            seen.add(value)
            out.append(Entity(kind=EntityKind.PHONE, value=value, raw=m.group(1)))
    return out


def _amount_value(num: str, unit: str) -> int:
    n = float(num.replace(",", ""))
    mult = _MULT.get(unit.strip().lower(), 1)
    return int(round(n * mult))


def extract(text: str) -> list[Entity]:
    """Return every entity found in text, de-duplicated, in a stable order."""
    t = normalise_text(text)
    out: list[Entity] = []
    seen: set[tuple[EntityKind, str]] = set()

    def add(e: Entity) -> None:
        key = (e.kind, e.value)
        if key not in seen:
            seen.add(key)
            out.append(e)

    # UPI IDs and e-mails first, so their domains are not picked up as URLs.
    at_spans: list[tuple[int, int]] = []
    for m in _AT_RE.finditer(t):
        user, handle = m.group(1), m.group(2).rstrip(".")
        at_spans.append(m.span())
        if "." in handle:
            add(Entity(kind=EntityKind.EMAIL, value=f"{user}@{handle}".lower(), raw=m.group(0)))
        else:
            add(Entity(kind=EntityKind.UPI, value=f"{user}@{handle}".lower(), raw=m.group(0)))

    for m in _URL_RE.finditer(t):
        start, end = m.span()
        if any(a <= start < b for a, b in at_spans):
            continue
        raw = _clean_url(m.group("url"))
        host = url_host(normalise_url(raw))
        # Skip things like "Rs.500" or "e.g" that look like domains but are not.
        if not host or "." not in host:
            continue
        if host.replace(".", "").isdigit() and host.count(".") != 3:
            continue
        add(Entity(kind=EntityKind.URL, value=normalise_url(raw), raw=raw))

    for e in _phone_entities(t):
        add(e)

    for m in _SEBI_RE.finditer(t):
        add(
            Entity(
                kind=EntityKind.SEBI_REG,
                value=(m.group(1) + m.group(2)).upper(),
                raw=m.group(0),
            )
        )

    for m in _AMOUNT_RE.finditer(t):
        num = m.group("a") or m.group("b")
        unit = m.group("u1") or m.group("u2") or ""
        if num:
            add(Entity(kind=EntityKind.AMOUNT, value=str(_amount_value(num, unit)), raw=m.group(0)))

    for m in _RETURN_RE.finditer(t):
        window = t[max(0, m.start() - 40) : m.end() + 40]
        has_period = bool(m.group("period"))
        if not has_period and not _RETURN_WORDS.search(window):
            continue
        pct = m.group("pct")
        period = re.sub(r"\s+", " ", (m.group("period") or "").lower()).strip()
        value = f"{pct}% {period}".strip()
        add(Entity(kind=EntityKind.RETURN_CLAIM, value=value, raw=m.group(0).strip()))
    for m in _MULTIPLIER_RE.finditer(t):
        add(Entity(kind=EntityKind.RETURN_CLAIM, value=m.group(0).lower(), raw=m.group(0)))

    for m in _KNOWN_APP_RE.finditer(t):
        canonical = next(a for a in KNOWN_APPS if a.lower() == m.group(1).lower())
        add(Entity(kind=EntityKind.APP_NAME, value=canonical, raw=m.group(0)))
    for m in _APP_PHRASE_RE.finditer(t):
        name = m.group(1).strip()
        if name.split()[0] in _APP_STOPWORDS:
            name = " ".join(name.split()[1:])
        if name:
            add(Entity(kind=EntityKind.APP_NAME, value=name, raw=m.group(0)))

    return out


def entities_of(entities: list[Entity], kind: EntityKind) -> list[Entity]:
    return [e for e in entities if e.kind == kind]
