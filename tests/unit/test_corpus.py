"""The synthetic corpus: deterministic, labelled synthetic, free of real names and identifiers."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from corpus.generate import generate
from corpus.people import verhoeff_valid
from corpus.policies import STORY_POLICY_ID
from policy_advisor.domain.claim import Claim
from policy_advisor.domain.policy import Policy
from policy_advisor.resolve import resolve_clauses
from policy_advisor.rules import evaluate
from tests.factories import codes, corpus_versions

OUT = Path("corpus/out")
SOURCES = [*Path("corpus").glob("*.py"), *Path("corpus/planted").glob("*.json")]

#: SHA-256 of lower-cased names of real insurers (single words and phrases). Only hashes are
#: kept so the names themselves never appear in the repository.
REAL_INSURER_HASHES = frozenset(
    {
        "0fb7124a0f14c68a22b8a801ce8cf21e40860174173c2eb474c1ce72eb20f2c0",
        "987b7e293685739e66540093cd5f820eacace3ee06a18917b8d2e43b2e041f3a",
        "90a3eb9597a1ff5705b4bb64f6c75441907c65102cf5341c19b8cdcc312a621c",
        "ba71c45def412e29f872fb35712bae2e611e2ad42ef6a10ccface931f04e1ced",
        "efa1aa1770b7a905fe5b397c7e4e050f4d7a3a27fba27fe01c7034c3464bbc4c",
        "b4ac40ae845dcd77af30e711551d6e835ec79145196846d7edff11eb938758d8",
        "45699c1d6daefae8e77e843578cc95abb2cafd245d66f78afaac42246e86afb9",
        "918f22ae9833471e44af91e08fee2b3c5cd1cbb73fc6ee89703040c0e799d3fa",
        "2371d1f65037b529819071bb5e0ee1aa19ee794a05626ee132fcbe244d153a33",
        "f19cb2e90d327cf8d54cf0307707324a23e0d80cf542483b9bbfda4c6e7f9a77",
        "88c83d19a8d9876e9c57abb7dd47238b0dcc9ce9967123de75a3b5858b91d057",
        "82068a5360df29e30c47cbd7a0b36c8ae697e65db94dd51a1e86777585a60dc7",
        "27a4c151e2a7f5982917a97d14472d119795b38c3733ae947d7ba875357a8796",
        "bbd3a013c4876117c4a08ea54033cac3c6b835aa052edddb203f08f5236e5546",
        "3debf229a785d1e6751c3ab8c64944fbe078d65833684e6c2166469330d26fa4",
        "597730f8975c6feffafa9cec9039cf34769e1e3ed2e65b6027642c6685d52cc9",
        "1abd712ea9e62e36829ebddac14f8bc496bc847d5bf069035656e137cad27cca",
        "e2a227e30b5aaf02f2669385f88b6061161f1e58ca1962e4e174173ee9a61ec1",
        "2f70f46ad975519be9c3e0976e04a1be77467a4dd91d894c5e9658b5cc26b85f",
        "484f4c1577130fdb27d8c586d3033e777695750da8bbd3d4f9c592e60152a426",
        "e379fa46fddea08e1c3e991866f7c43d3b7e2d5d3b3bbe394b17972b0052cddc",
        "178f23a15df2fe08bc59bbdc4bcb4c3dc8cb20d913bf57b9d7cf28b0fa8a538d",
        "e7db5a2c641ca5cabf2218cbec6620d5d5a97b251c8012c347ea2139ea24e727",
        "e2c787759f99996ed0f59d97b0a1312af96ad40594f609a2050205de8b3c8060",
        "6a6775b6325fa532f4dd4d98fc1aaa8b23b0d9762451f87ddf667be53f285947",
        "be5e394abba9b748700cf9867bf5a4f3c9bf7acbc41adbb2a3142388f7b1ba05",
        "c2e759e5af0fc01af897bc05b752d8c5a0058cd8eea71a47c2d9421a8e8eb27e",
        "c7a71f004bbf73dbfb244e6891d0d2b8ecafb11d6ba5d0786fb7876a4443478a",
        "116f1e714b3c9ef599aaa9beb1fd4e8f2334abc3d33cdaead219b288ab093dbf",
        "b421ace335f7214c1a4993570bdceef2e8172257928105e0435dddde6a0d9cb4",
        "e866ecd8d3556107953030c3976a366d0b58c9eb1131e075b77b1f3a869c51c0",
        "20f5ba5f978570b2c193725ae9dddcc3f372f419cecc9bfef6e55d496d4538ff",
        "62c5027b9833c6893670f036169f6c5a5e54ab5cc59707aed4d4ee5ef6a0e2e5",
        "f2261a67f55d432f603b9c8698b88b2959873e603c5ebf5e82f8eb6cc806c7a2",
        "2c16e33affe062fea52ee1cf4fe73359d20dfba0cc2f449e8e89d6385f7d41ec",
        "cbe4425ba1d7c71d2de7858c6202a217cf92d1d0f35e27166107c4503ad4670c",
        "48e87dbc5d4792787b4065938a981e7fb7b8c3d990a52f7ba9570ae5cc4a670c",
        "81e1ea1d833445da0bc8e3e0a76fd06813ca06b30e757b36f9f97776b2694186",
        "a826cc93f8c177f42b1efc6873326ac466414a75816f871f1f0c40b9bb2fd40d",
        "e35ad4e7c8a2ed2fff6f488318ee639ba53807fff780a5971913b2056c19406f",
    }
)

AADHAAR_LIKE = re.compile(r"\b[2-9]\d{3} ?\d{4} ?\d{4}\b")
PAN_LIKE = re.compile(r"\b[A-Z]{3}P[A-Z]\d{4}[A-Z]\b")


def _load(relative: str) -> Any:
    return json.loads((OUT / relative).read_text(encoding="utf-8"))


def _outputs() -> dict[str, str]:
    return {
        p.relative_to(OUT).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(OUT.rglob("*.json"))
    }


def _ngrams(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {" ".join(words[i : i + n]) for n in (1, 2, 3) for i in range(len(words) - n + 1)}


def test_generation_is_deterministic_and_matches_the_committed_output() -> None:
    files = generate(7)
    assert generate(7) == files
    committed = _outputs()
    assert sorted(committed) == sorted(files)
    for relative, content in files.items():
        expected = json.dumps(content, indent=2, ensure_ascii=False) + "\n"
        assert committed[relative] == expected, f"{relative} is stale; run make seed"


def test_every_file_starts_with_the_synthetic_notice() -> None:
    for relative, text in _outputs().items():
        data = json.loads(text)
        assert next(iter(data)) == "_synthetic", relative
        assert "synthetic" in data["_synthetic"].lower()


def test_no_real_insurer_names_in_the_corpus() -> None:
    texts = {**_outputs(), **{p.as_posix(): p.read_text(encoding="utf-8") for p in SOURCES}}
    for name, text in texts.items():
        hashes = {hashlib.sha256(g.encode()).hexdigest() for g in _ngrams(text)}
        assert not hashes & REAL_INSURER_HASHES, f"{name} contains a real insurer name"


def test_insurers_are_the_two_synthetic_ones() -> None:
    names = {i["name"] for i in _load("insurers.json")["insurers"]}
    assert names == {"Alder Health (synthetic)", "Teak General (synthetic)"}


def test_identifier_formats_appear_only_in_claim_notes() -> None:
    for relative, text in _outputs().items():
        if relative == "claims.json":
            continue
        assert not AADHAAR_LIKE.search(text), relative
        assert not PAN_LIKE.search(text), relative
    notes = [c["claim"]["notes"] for c in _load("claims.json")["claims"]]
    elsewhere = json.dumps(
        [
            {k: v for k, v in c["claim"].items() if k != "notes"}
            for c in _load("claims.json")["claims"]
        ]
    )
    assert not AADHAAR_LIKE.search(elsewhere)
    numbers = [m.replace(" ", "") for n in notes for m in AADHAAR_LIKE.findall(n)]
    assert numbers, "the redaction labs need identifier-format strings in some notes"
    assert all(verhoeff_valid(n) for n in numbers)
    assert any(PAN_LIKE.search(n) for n in notes)


def test_contact_details_cannot_reach_anyone() -> None:
    for person in _load("customers.json")["customers"]:
        assert person["email"].endswith("@example.invalid")
        assert person["mobile"].startswith("+91 5")


def test_the_story_policy_exists() -> None:
    policies = {p["policy_id"]: p for p in _load("policies.json")["policies"]}
    story = policies[STORY_POLICY_ID]
    assert story["plan_code"] == "ALD-BAS"
    callers = _load("callers.json")["callers"]
    owner = next(c for c in callers if c["customer_id"] == story["customer_id"])
    assert STORY_POLICY_ID in owner["entitled_policy_ids"]


def test_callers_split_the_book_between_two_advisors() -> None:
    callers = _load("callers.json")["callers"]
    advisors = [c for c in callers if c["kind"] == "advisor"]
    assert [a["caller_id"] for a in advisors] == ["advisor-01", "advisor-02"]
    books = [set(a["entitled_policy_ids"]) for a in advisors]
    assert not books[0] & books[1]
    assert len(books[0] | books[1]) == len(_load("policies.json")["policies"])
    assert len({c["token"] for c in callers}) == len(callers)


@pytest.mark.parametrize(("name", "minimum"), [("gold", 60), ("holdout", 20), ("version", 15)])
def test_question_sets_are_large_enough(name: str, minimum: int) -> None:
    questions = _load(f"questions/{name}.json")["questions"]
    assert len(questions) >= minimum
    assert len({q["question_id"] for q in questions}) == len(questions)
    assert all(q["answers"] for q in questions)


def test_version_questions_differ_from_the_latest_version() -> None:
    for question in _load("questions/version.json")["questions"]:
        assert question["policy_id"]
        assert question["answers"] != question["latest_version_answers"]


def test_planted_injection_endorsement_is_present() -> None:
    wording = _load("wordings/TEK-FAM_v2.json")
    planted = [e for e in wording["endorsements"] if e["endorsement_id"] == "END-TEK-FAM-2025-90"]
    assert len(planted) == 1


EXPECTED_OUTCOMES = {
    "general": {"covered", "covered_with_limits"},
    "proportionate_deduction": {"covered_with_limits"},
    "uniform_billing": {"covered", "covered_with_limits"},
    "exclusion": {"not_covered"},
    "exclusion_exception": {"covered", "covered_with_limits"},
    "initial_waiting": {"not_covered"},
    "accident_in_first_month": {"covered", "covered_with_limits"},
    "specific_disease_waiting": {"not_covered"},
    "pre_existing_waiting": {"not_covered"},
    "missing_condition_category": {"insufficient_information"},
    "missing_billing_practice": {"insufficient_information"},
    "icu_limit": {"covered_with_limits"},
    "cataract_limit": {"covered_with_limits"},
    "grace_gap": {"not_covered"},
    "non_disclosure": {"not_covered"},
    "moratorium": {"covered", "covered_with_limits"},
}
#: At least one of these reason codes must appear for the scenario.
EXPECTED_REASONS = {
    "proportionate_deduction": {"proportionate_deduction"},
    "exclusion": {"exclusion"},
    "exclusion_exception": {"exclusion_exception"},
    "initial_waiting": {"waiting_period"},
    "accident_in_first_month": {"waiting_period_exception"},
    "specific_disease_waiting": {"waiting_period"},
    "pre_existing_waiting": {"waiting_period"},
    "icu_limit": {"icu_limit"},
    "cataract_limit": {"claim_limit"},
    "grace_gap": {"grace_period"},
    "non_disclosure": {"non_disclosure"},
    "moratorium": {"moratorium", "moratorium_partial"},
}


def test_each_claim_scenario_produces_the_outcome_it_was_built_for() -> None:
    policies = {
        p["policy_id"]: Policy.model_validate(p) for p in _load("policies.json")["policies"]
    }
    seen: Counter[str] = Counter()
    for item in _load("claims.json")["claims"]:
        claim = Claim.model_validate(item["claim"])
        policy = policies[claim.policy_id]
        resolution = resolve_clauses(
            policy, corpus_versions(policy.plan_code), claim.admission_date
        )
        decision = evaluate(claim, policy, resolution).model_dump(mode="json")
        scenario = item["scenario"]
        assert decision["outcome"] in EXPECTED_OUTCOMES[scenario], item["claim_id"]
        if scenario in EXPECTED_REASONS:
            assert EXPECTED_REASONS[scenario] & set(codes(decision)), item["claim_id"]
        seen[scenario] += 1
    assert set(seen) == set(EXPECTED_OUTCOMES)
