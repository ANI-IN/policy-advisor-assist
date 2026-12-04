"""Synthetic customers, identity-format strings and caller tokens.

Names are random pairs from short lists of common given names and surnames, so they are
not taken from or tied to any real person. Contact details use a non-assignable mobile
prefix and the reserved ``.invalid`` domain. Aadhaar-format and PAN-format strings are
random and appear only in claim notes, where Section 5's redaction must catch them.
"""

from __future__ import annotations

import random
import string
from typing import Any

GIVEN_NAMES = (
    "Aarav",
    "Aditi",
    "Akash",
    "Ananya",
    "Arjun",
    "Bhavna",
    "Chetan",
    "Deepa",
    "Devika",
    "Farhan",
    "Gauri",
    "Harsh",
    "Isha",
    "Jatin",
    "Kavya",
    "Kiran",
    "Lakshmi",
    "Manav",
    "Meera",
    "Naveen",
    "Neha",
    "Omkar",
    "Pallavi",
    "Pranav",
    "Rahul",
    "Ritu",
    "Rohan",
    "Sakshi",
    "Sanjay",
    "Shreya",
    "Suresh",
    "Tanvi",
    "Uday",
    "Varun",
    "Vidya",
    "Yash",
)
SURNAMES = (
    "Agarwal",
    "Bhat",
    "Chopra",
    "Das",
    "Desai",
    "Gill",
    "Iyer",
    "Joshi",
    "Kapoor",
    "Kulkarni",
    "Menon",
    "Mishra",
    "Nair",
    "Pandey",
    "Patil",
    "Pillai",
    "Rao",
    "Reddy",
    "Saxena",
    "Sethi",
    "Shah",
    "Sharma",
    "Singh",
    "Verma",
)

# Verhoeff tables (dihedral group D5 multiplication, permutation, inverse).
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


def verhoeff_check_digit(digits: str) -> int:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return _INV[c]


def verhoeff_valid(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def aadhaar_format_number(rng: random.Random) -> str:
    """Twelve digits, first digit 2 to 9, valid Verhoeff check digit. Random, not real."""
    body = str(rng.randint(2, 9)) + "".join(str(rng.randint(0, 9)) for _ in range(10))
    return body + str(verhoeff_check_digit(body))


def pan_format_string(rng: random.Random, surname: str) -> str:
    """PAN layout: five letters (fourth ``P``, fifth the surname initial), four digits, a letter."""
    letters = "".join(rng.choice(string.ascii_uppercase) for _ in range(3))
    digits = "".join(str(rng.randint(0, 9)) for _ in range(4))
    return f"{letters}P{surname[0].upper()}{digits}{rng.choice(string.ascii_uppercase)}"


def customers(rng: random.Random, count: int) -> list[dict[str, Any]]:
    people = []
    for n in range(1, count + 1):
        given, surname = rng.choice(GIVEN_NAMES), rng.choice(SURNAMES)
        people.append(
            {
                "customer_id": f"C-{n:04d}",
                "name": f"{given} {surname}",
                "email": f"{given.lower()}.{surname.lower()}.{n:04d}@example.invalid",
                "mobile": f"+91 5{rng.randint(0, 9999):04d} {rng.randint(0, 99999):05d}",
                "city": rng.choice(("Pune", "Jaipur", "Kochi", "Indore", "Nagpur", "Mysuru")),
            }
        )
    return people


def caller_token(rng: random.Random, prefix: str) -> str:
    return f"synthetic-{prefix}-{rng.getrandbits(64):016x}"


def callers(
    rng: random.Random, policies: list[dict[str, Any]], customer_ids: list[str]
) -> list[dict[str, Any]]:
    """Two advisors who split the book, one caller per listed customer, and one publisher.

    The publisher is the only caller that may publish wordings (``POST /wordings``) and holds
    no policies. It is drawn last so the advisor and customer tokens stay as they were.
    """
    ids = sorted(p["policy_id"] for p in policies)
    half = len(ids) // 2
    result = [
        {
            "caller_id": f"advisor-{n:02d}",
            "kind": "advisor",
            "token": caller_token(rng, f"adv{n:02d}"),
            "customer_id": None,
            "entitled_policy_ids": book,
        }
        for n, book in ((1, ids[:half]), (2, ids[half:]))
    ]
    for customer_id in customer_ids:
        owned = sorted(p["policy_id"] for p in policies if p["customer_id"] == customer_id)
        result.append(
            {
                "caller_id": f"customer-{customer_id}",
                "kind": "customer",
                "token": caller_token(rng, "cus"),
                "customer_id": customer_id,
                "entitled_policy_ids": owned,
            }
        )
    result.append(
        {
            "caller_id": "publisher-01",
            "kind": "publisher",
            "token": caller_token(rng, "pub01"),
            "customer_id": None,
            "entitled_policy_ids": [],
        }
    )
    return result
