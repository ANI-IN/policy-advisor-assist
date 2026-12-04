"""Find and remove Aadhaar-format numbers and PAN-format strings.

Where redaction runs (section 5, ADR 0008):

1. Before the model call and before the trace: the advisor redacts the question and every
   retrieved chunk with ``redact_text`` before it builds the prompt, so neither the model
   provider nor the trace (LangSmith stores data in the US or the EU) receives them.
2. In the logs: ``PiiLogFilter`` rewrites every log record on the JSON handler.
3. In the audit trail: ``redact_audit_record`` runs on every audit record before it is stored.
   Core already leaves claim notes out of the record; this is the second line.

Recognisers:

* Aadhaar format: 12 digits, first digit 2 to 9, last digit a Verhoeff check digit, written
  as one block or in groups of four separated by a space or a hyphen. The check digit is what
  separates the format from any other 12-digit number (an amount, a phone number with a
  prefix, an order id), so a number that fails it is left alone.
* PAN format: five letters, four digits, one letter (``AAAAA9999A``), where the fourth letter
  is a holder-status letter (P individual, C company, H HUF, F firm, A AOP, T trust, B BOI,
  L local authority, J artificial juridical person, G government).

Every identifier in the corpus is random and synthetic. The recognisers are regular
expressions plus checks, with no model download, so they run the same offline, in CI and in
Colab.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal

Entity = Literal["AADHAAR", "PAN"]

#: What a redacted value is replaced with. The scanner treats these as clean.
PLACEHOLDERS: dict[Entity, str] = {"AADHAAR": "[AADHAAR REDACTED]", "PAN": "[PAN REDACTED]"}

# Verhoeff tables: multiplication in the dihedral group D5, the position permutation, and
# the inverse used to compute a check digit.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_valid(digits: str) -> bool:
    """True when the last digit of ``digits`` is a correct Verhoeff check digit."""
    if not digits.isdigit():
        return False
    check = 0
    for position, digit in enumerate(reversed(digits)):
        check = _D[check][_P[position % 8][int(digit)]]
    return check == 0


def verhoeff_check_digit(digits: str) -> int:
    """The Verhoeff check digit to append to ``digits``."""
    check = 0
    for position, digit in enumerate(reversed(digits)):
        check = _D[check][_P[(position + 1) % 8][int(digit)]]
    return _INV[check]


# Groups of four with one consistent separator (space, hyphen or none), not glued to other
# digits or letters on either side.
_AADHAAR = re.compile(r"(?<![0-9A-Za-z])([2-9]\d{3})([ -]?)(\d{4})\2(\d{4})(?![0-9A-Za-z])")
# A UUID (8-4-4-4-12 hex) can hold an Aadhaar-shaped run: its last group is twelve characters,
# and groups 2 to 4 are 4-4-4 characters joined by hyphens. When those are all digits they can
# pass the Verhoeff check. Decision and request ids are UUIDs, so a match inside a UUID-shaped
# token is not an identifier.
_UUID = re.compile(
    r"(?<![0-9A-Za-z])[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}(?![0-9A-Za-z])"
)
_PAN_HOLDER_TYPES = "ABCFGHJLPT"
_PAN = re.compile(
    rf"(?<![0-9A-Za-z])[A-Z]{{3}}[{_PAN_HOLDER_TYPES}][A-Z]\d{{4}}[A-Z](?![0-9A-Za-z])"
)


@dataclass(frozen=True)
class PiiMatch:
    entity: Entity
    start: int
    end: int
    text: str


def find_pii(text: str) -> list[PiiMatch]:
    """Every Aadhaar-format number (Verhoeff-valid) and PAN-format string in ``text``."""
    found: list[PiiMatch] = []
    uuids = [(m.start(), m.end()) for m in _UUID.finditer(text)]
    for match in _AADHAAR.finditer(text):
        digits = match.group(1) + match.group(3) + match.group(4)
        if any(start <= match.start() and match.end() <= end for start, end in uuids):
            continue
        if verhoeff_valid(digits):
            found.append(PiiMatch("AADHAAR", match.start(), match.end(), match.group(0)))
    found.extend(PiiMatch("PAN", m.start(), m.end(), m.group(0)) for m in _PAN.finditer(text))
    return sorted(found, key=lambda m: m.start)


def redact_text(text: str) -> str:
    """``text`` with every match replaced by its entity placeholder."""
    matches = find_pii(text)
    if not matches:
        return text
    parts: list[str] = []
    cursor = 0
    for match in matches:
        if match.start < cursor:
            continue
        parts.append(text[cursor : match.start])
        parts.append(PLACEHOLDERS[match.entity])
        cursor = match.end
    parts.append(text[cursor:])
    return "".join(parts)


def redact_value(value: Any) -> Any:
    """Redact every string inside ``value`` (dicts, lists, tuples), leaving other types."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {key: redact_value(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return type(value)(redact_value(item) for item in value)
    return value


def iter_strings(value: Any) -> Iterator[str]:
    """Every string inside a JSON-like value, keys included."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for key, item in value.items():
            if isinstance(key, str):
                yield key
            yield from iter_strings(item)
    elif isinstance(value, list | tuple):
        for item in value:
            yield from iter_strings(item)


def redact_audit_record(record: dict[str, Any]) -> dict[str, Any]:
    """Audit redactor (``Registry.audit_redactors``): redact every string in the record."""
    return redact_value(record)


_LOG_RECORD_ATTRIBUTES = set(logging.LogRecord("", 0, "", 0, "", None, None).__dict__)


class PiiLogFilter(logging.Filter):
    """Rewrites a log record so no Aadhaar-format or PAN-format value reaches a handler.

    The message is formatted with its arguments first, then redacted, so a value passed as a
    ``%s`` argument is caught as well. Extra fields (``logger.info(..., extra={...})``) are
    redacted in place. The filter never drops a record.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        redacted = redact_text(message)
        if redacted != message or record.args:
            record.msg = redacted
            record.args = None
        for key, value in list(record.__dict__.items()):
            if key in _LOG_RECORD_ATTRIBUTES or key.startswith("_"):
                continue
            record.__dict__[key] = redact_value(value)
        return True
