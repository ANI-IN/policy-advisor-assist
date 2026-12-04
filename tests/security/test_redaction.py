"""Aadhaar-format and PAN-format recognisers, the log filter and the audit redactor."""

from __future__ import annotations

import io
import json
import logging
import random

import pytest

from policy_advisor.security.redaction import (
    PLACEHOLDERS,
    PiiLogFilter,
    find_pii,
    redact_audit_record,
    redact_text,
    verhoeff_check_digit,
    verhoeff_valid,
)
from tests.conftest import CORPUS


def synthetic_aadhaar(seed: int) -> str:
    """A random 12-digit Aadhaar-format number with a correct Verhoeff check digit."""
    rng = random.Random(seed)  # noqa: S311 - test data, not a secret
    body = str(rng.randint(2, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(10))
    return body + str(verhoeff_check_digit(body))


def test_verhoeff_check_digit_round_trip() -> None:
    for seed in range(50):
        number = synthetic_aadhaar(seed)
        assert verhoeff_valid(number)
        wrong = number[:-1] + str((int(number[-1]) + 1) % 10)
        assert not verhoeff_valid(wrong)


def test_verhoeff_catches_adjacent_transposition() -> None:
    number = synthetic_aadhaar(3)
    swapped = next(
        number[:i] + number[i + 1] + number[i] + number[i + 2 :]
        for i in range(len(number) - 1)
        if number[i] != number[i + 1]
    )
    assert not verhoeff_valid(swapped)


@pytest.mark.parametrize("separator", ["", " ", "-"])
def test_aadhaar_found_in_each_written_form(separator: str) -> None:
    n = synthetic_aadhaar(11)
    written = separator.join([n[:4], n[4:8], n[8:]])
    matches = find_pii(f"Insured's id {written}, admitted on 2025-10-01.")
    assert [(m.entity, m.text) for m in matches] == [("AADHAAR", written)]


def test_twelve_digit_numbers_that_are_not_aadhaar_are_left_alone() -> None:
    n = synthetic_aadhaar(12)
    bad_check = n[:-1] + str((int(n[-1]) + 1) % 10)
    starts_with_one = "1" + n[1:]
    mixed = f"{n[:4]} {n[4:8]}-{n[8:]}"
    glued = f"X{n}"
    for text in (bad_check, starts_with_one, mixed, glued, f"{n}7"):
        assert find_pii(text) == [], text


def test_uuid_tail_is_not_an_identifier() -> None:
    tail = next(t for t in (synthetic_aadhaar(s) for s in range(200)) if t[0] in "23456789")
    decision_id = f"7f7f66ef-73a1-5bd5-8b29-{tail}"
    assert find_pii(f"decision {decision_id}") == []
    assert find_pii(f"id {tail}") != []


def test_digits_inside_a_uuid_are_not_an_identifier() -> None:
    # Groups 2 to 4 of a UUID are 4-4-4 characters joined by hyphens, the hyphenated Aadhaar
    # layout. When they are all digits and pass the check digit, they are still part of an id.
    middle = next(
        f"{n[:4]}-{n[4:8]}-{n[8:]}"
        for n in (synthetic_aadhaar(s) for s in range(200))
        if n[0] in "23456789"
    )
    decision_id = f"7f7f66ef-{middle}-5bd5a8b2c3d4"
    assert find_pii(f'{{"decision_id": "{decision_id}"}}') == []
    assert find_pii(f"id {middle}") != []


def test_pan_format_with_a_holder_status_letter() -> None:
    assert [m.text for m in find_pii("PAN ABCPE1234F on file")] == ["ABCPE1234F"]
    assert find_pii("ABCDE1234F") == []  # D is not a holder-status letter
    assert find_pii("XABCPE1234F") == []
    assert find_pii("TEK-FAM-6.9 P-2246 CLM-00043") == []


def test_redact_text_replaces_every_match() -> None:
    n = synthetic_aadhaar(5)
    text = f"Aadhaar {n}; PAN ABCPE1234F; ok"
    redacted = redact_text(text)
    assert redacted == f"Aadhaar {PLACEHOLDERS['AADHAAR']}; PAN {PLACEHOLDERS['PAN']}; ok"
    assert find_pii(redacted) == []


def test_every_identifier_in_the_corpus_claim_notes_is_redacted() -> None:
    claims = json.loads((CORPUS / "claims.json").read_text(encoding="utf-8"))["claims"]
    notes = [c["claim"]["notes"] for c in claims if c["claim"].get("notes")]
    with_ids = [n for n in notes if find_pii(n)]
    assert with_ids, "the corpus plants Aadhaar-format and PAN-format values in claim notes"
    assert all(find_pii(redact_text(n)) == [] for n in with_ids)


def test_audit_redactor_reaches_nested_values() -> None:
    n = synthetic_aadhaar(8)
    record = {
        "claim": {"policy_id": "P-2101", "extra": [f"id {n}", {"pan": "ABCPE1234F"}]},
        "amount": 1200,
    }
    redacted = redact_audit_record(record)
    assert redacted["amount"] == 1200
    assert redacted["claim"]["policy_id"] == "P-2101"
    assert find_pii(json.dumps(redacted)) == []


def test_log_filter_redacts_message_arguments_and_extras() -> None:
    n = synthetic_aadhaar(9)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(PiiLogFilter())
    handler.setFormatter(logging.Formatter("%(message)s %(note)s"))
    logger = logging.getLogger("tests.security.redaction")
    logger.addHandler(handler)
    logger.propagate = False
    try:
        logger.warning("claim note %s", f"Aadhaar {n}", extra={"note": "PAN ABCPE1234F"})
    finally:
        logger.removeHandler(handler)
    out = stream.getvalue()
    assert n not in out
    assert "ABCPE1234F" not in out
    assert PLACEHOLDERS["AADHAAR"] in out
    assert PLACEHOLDERS["PAN"] in out
