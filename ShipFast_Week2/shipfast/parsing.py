"""T1–T3: parsing helpers. Rules: TASKS.md and DATASET.md."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

# DATASET.md §5 "Money": these tokens mean "no value".
_EMPTY_AMOUNTS = {"", "-", "n/a", "na", "null", "none"}
# Currency tokens to strip (case-insensitive): so'm, som, UZS, USD, KZT.
_CURRENCY_TOKENS = re.compile(r"(?i)so'm|som|uzs|usd|kzt")
# Whitespace variants (incl. NBSP U+00A0, narrow NBSP U+202F, thin space U+2009) and "$".
_JUNK = re.compile(r"[\s\u00a0\u202f\u2009$]")


def _bad(value):
    raise ValueError(f"invalid amount: {value!r}")


def parse_amount(value) -> Decimal | None:
    """T1. A money string (or int/Decimal) -> Decimal with exactly 2 decimals, None if empty, ValueError if invalid."""
    # Stage 1: empty tokens -> None.
    if value is None:
        return None
    if isinstance(value, bool):  # bool is an int subclass; not a valid amount
        _bad(value)
    if isinstance(value, Decimal):
        if not value.is_finite():  # NaN / Infinity are not amounts
            _bad(value)
        # "More than two decimal places raises ValueError."
        if value.as_tuple().exponent < -2:
            _bad(value)
        return value.quantize(Decimal("0.01"))
    if isinstance(value, int):
        return Decimal(value).quantize(Decimal("0.01"))
    if not isinstance(value, str):
        _bad(value)

    s = value.strip()
    if s.casefold() in _EMPTY_AMOUNTS:
        return None

    # Stage 2: remove currency tokens, "$" and all whitespace variants.
    s = _CURRENCY_TOKENS.sub("", s)
    s = _JUNK.sub("", s)
    if s in ("", "-"):
        return None
    # Only ASCII digits are allowed: "²" or other Unicode digits would pass isdigit()
    # but break Decimal() with a non-ValueError exception.
    if not s.isascii():
        _bad(value)

    # Stage 3: leading "-" makes the amount negative.
    negative = False
    if s.startswith("-"):
        negative = True
        s = s[1:]

    # Stage 4: decide what "." and "," mean, then validate grouping.
    dot, com = s.count("."), s.count(",")
    if dot and com:
        # Both kinds: whichever comes last is the decimal separator.
        if s.rfind(".") > s.rfind(","):
            dec, thou = ".", ","
        else:
            dec, thou = ",", "."
    elif dot or com:
        sep = "." if dot else ","
        n = dot + com
        after = len(s) - s.rfind(sep) - 1
        if n > 1:
            dec, thou = None, sep          # appears multiple times -> thousands
        elif after in (1, 2):
            dec, thou = sep, None           # followed by 1-2 digits -> decimal
        elif after == 3:
            dec, thou = None, sep           # followed by exactly 3 digits -> thousands
        else:
            _bad(value)
    else:
        dec = thou = None

    if dec:
        int_str, _, dec_part = s.partition(dec)
        if thou:
            groups = int_str.split(thou)
            # First group 1-3 digits, later groups exactly 3.
            if not (1 <= len(groups[0]) <= 3) or not groups[0].isdigit():
                _bad(value)
            for g in groups[1:]:
                if len(g) != 3 or not g.isdigit():
                    _bad(value)
            int_part = "".join(groups)
        else:
            int_part = int_str
        if not int_part.isdigit():
            _bad(value)
        # The decimal separator must be followed by 1-2 digits ("1,250." is invalid, like "12.").
        if not (1 <= len(dec_part) <= 2) or not dec_part.isdigit():
            _bad(value)
    else:
        if thou:
            groups = s.split(thou)
            if not (1 <= len(groups[0]) <= 3) or not groups[0].isdigit():
                _bad(value)
            for g in groups[1:]:
                if len(g) != 3 or not g.isdigit():
                    _bad(value)
            int_part = "".join(groups)
        else:
            int_part = s  # plain integer, no separators
        if not int_part.isdigit():
            _bad(value)
        dec_part = ""

    # Stage 5: build the Decimal with exactly 2 decimals.
    result = Decimal(int_part + ("." + dec_part if dec_part else ""))
    if negative:
        result = -result
    return result.quantize(Decimal("0.01"))


# DATASET.md §5 "Datetimes": Tashkent is UTC+5, no daylight saving.
_TASHKENT = dt.timezone(dt.timedelta(hours=5))
# Local (naive) timestamp formats. Every one includes a time: a date alone is not a datetime.
_DT_FORMATS = (
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M",
    "%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M",
    "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M",
)
_DATE_FORMATS = ("%Y-%m-%d", "%d.%m.%Y", "%m/%d/%Y")
# "<local datetime>" followed by "Z" or an offset such as "+05:00" / "-0300".
_ZONE_RE = re.compile(r"(.+?)(Z|z|[+-](\d{2}):?(\d{2}))\Z")
_WEIGHT_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kg|g)?\Z", re.IGNORECASE)


def parse_datetime(value) -> dt.datetime | None:
    """T2. Any supported timestamp -> NAIVE datetime in Tashkent local time (UTC+5). None if empty."""
    if value is None:
        return None
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            return value
        return value.astimezone(_TASHKENT).replace(tzinfo=None)
    s = str(value).strip()
    if not s:
        return None
    # 9-11 digits: Unix epoch seconds (UTC) -> Tashkent.
    if s.isascii() and s.isdigit() and 9 <= len(s) <= 11:
        return dt.datetime.fromtimestamp(int(s), dt.timezone.utc).astimezone(_TASHKENT).replace(tzinfo=None)
    # Ending in Z or carrying a UTC offset: cut the zone off, parse the rest with the
    # same strict formats (so "2026-11-11Z" without a time is still an error), then convert.
    m = _ZONE_RE.match(s)
    if m:
        local = _parse_local(m.group(1), value)
        zone = m.group(2)
        if zone in ("Z", "z"):
            offset = dt.timedelta(0)
        else:
            sign = -1 if zone[0] == "-" else 1
            if int(m.group(4)) >= 60:
                raise ValueError(f"invalid datetime: {value!r}")
            offset = sign * dt.timedelta(hours=int(m.group(3)), minutes=int(m.group(4)))
        aware = local.replace(tzinfo=dt.timezone(offset))
        return aware.astimezone(_TASHKENT).replace(tzinfo=None)
    return _parse_local(s, value)


def _parse_local(s: str, original) -> dt.datetime:
    """Parse a datetime without a zone using the allowed formats only."""
    for fmt in _DT_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"invalid datetime: {original!r}")


def parse_date(value) -> dt.date | None:
    """T2. YYYY-MM-DD, DD.MM.YYYY or MM/DD/YYYY -> date. None if empty."""
    if value is None:
        return None
    if isinstance(value, dt.datetime):  # check datetime first: it is a subclass of date
        return value.date()
    if isinstance(value, dt.date):
        return value
    s = str(value).strip()
    if not s:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"invalid date: {value!r}")


def parse_weight(value) -> float | None:
    """T3. '1.5', '1,5', '2.25 kg', '1500g' -> kilograms rounded to 3 decimals. None if empty."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    m = _WEIGHT_RE.match(s)
    if not m:
        raise ValueError(f"invalid weight: {value!r}")
    kg = float(m.group(1).replace(",", "."))
    if (m.group(2) or "").lower() == "g":
        kg /= 1000.0
    return round(kg, 3)


def normalize_phone(value) -> str | None:
    """T3. Any Uzbek phone spelling -> '+998XXXXXXXXX', or None if it isn't a valid Uzbek number."""
    if value is None:
        return None
    # Only 0-9: str.isdigit() would also keep characters like "²".
    digits = "".join(ch for ch in str(value) if ch in "0123456789")
    if not digits:
        return None
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 9:
        return "+998" + digits
    if len(digits) == 10 and digits.startswith("8"):
        return "+998" + digits[1:]
    return None
