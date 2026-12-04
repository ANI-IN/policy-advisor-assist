"""Query understanding: expand short forms from the wordings' own terms, extract the filters.

Two deterministic steps, both built from the wording versions themselves (no model, no key):

1. **Expansion.** A question may use a short form the wordings never print. Two rules:

   * *initialism*: a capitalised token of 2 to 5 letters (``ICU``) is expanded to the phrase
     of as many consecutive words in the wordings whose initials spell it ("intensive care
     unit"); the most frequent phrase wins, ties alphabetical. Phrases that start or end with
     a stop word are not candidates.
   * *short form of a defined term*: a word of 4 letters or more that never appears in the
     wordings, and is the start of a word in a clause title ("co-pay" of "co-payment",
     "port" of "portability"), is expanded to that title word.

   The expansion is written into the question after the short form, in brackets, so dense
   search, BM25 and the reranker all see it: "Is ICU (intensive care unit) covered?". A
   short form with no match is left as it is: "IVF" stays, because no wording spells out
   in vitro fertilisation.

2. **Filter extraction.** The policy id (``P-2207``), the date (``2024-06-13``, "13 June 2024"
   or "June 13, 2024") and the plan, by its name in the wordings ("Alder Basic"). The resolver
   turns these into the scope the version filter uses; nothing here decides a version.

``RetrievalConfig.transform_query`` switches expansion on in the pipeline.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date

from policy_advisor.domain.clauses import Clause, WordingVersion

STOP_WORDS = frozenset(
    [
        "a", "an", "and", "any", "are", "as", "at", "be", "by", "for", "from", "has",
        "have", "in", "is", "it", "of", "on", "or", "the", "to", "under", "was", "with",
    ]
)  # fmt: skip
_WORD = re.compile(r"[a-z]+(?:-[a-z]+)*")
_INITIALISM = re.compile(r"(?<![A-Za-z0-9-])([A-Z]{2,5})(?![A-Za-z0-9-])")
_QUERY_WORD = re.compile(r"(?<![A-Za-z0-9])([a-z]+(?:-[a-z]+)*)(?![A-Za-z0-9])")
_SEGMENT = re.compile(r"[.,;:()\[\]!?]")
_POLICY = re.compile(r"\bP-\d{4}\b")
_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ],
        start=1,
    )
}
_DAY_MONTH_YEAR = re.compile(r"\b(\d{1,2}) ([A-Za-z]+),? (\d{4})\b")
_MONTH_DAY_YEAR = re.compile(r"\b([A-Za-z]+) (\d{1,2}),? (\d{4})\b")
_TITLE_CODE = re.compile(r"^Excl\d+\s+")
MIN_SHORT_FORM = 4


@dataclass(frozen=True)
class Expansion:
    term: str
    expansion: str
    rule: str  # "initialism" or "defined term"


@dataclass(frozen=True)
class QueryFilters:
    policy_id: str | None = None
    as_of: date | None = None
    plan_code: str | None = None


@dataclass(frozen=True)
class TransformedQuery:
    original: str
    text: str
    expansions: tuple[Expansion, ...]
    filters: QueryFilters


def _clauses(versions: Iterable[WordingVersion]) -> list[Clause]:
    clauses: list[Clause] = []
    for version in versions:
        clauses.extend(version.clauses)
        for endorsement in version.endorsements:
            clauses.extend(endorsement.clauses)
    return clauses


def _segments(text: str) -> list[list[str]]:
    return [_WORD.findall(part.lower()) for part in _SEGMENT.split(text)]


def _initials(words: Iterable[str]) -> str:
    return "".join(part[0] for word in words for part in word.split("-")).upper()


def mine_initialisms(clauses: Iterable[Clause], max_words: int = 5) -> dict[str, str]:
    """Initialism to phrase, from every run of 2 to ``max_words`` words in titles and texts."""
    counts: dict[str, Counter[str]] = {}
    for clause in clauses:
        for words in [*_segments(clause.title), *_segments(clause.text)]:
            for size in range(2, max_words + 1):
                for start in range(len(words) - size + 1):
                    run = words[start : start + size]
                    if run[0] in STOP_WORDS or run[-1] in STOP_WORDS:
                        continue
                    key = _initials(run)
                    if 2 <= len(key) <= 5:
                        counts.setdefault(key, Counter())[" ".join(run)] += 1
    return {
        key: min(phrases.items(), key=lambda item: (-item[1], item[0]))[0]
        for key, phrases in counts.items()
    }


class QueryTransformer:
    def __init__(
        self,
        initialisms: Mapping[str, str],
        vocabulary: Iterable[str],
        title_words: Mapping[str, int],
        plans: Mapping[str, str],
    ) -> None:
        self.initialisms = dict(initialisms)
        self.vocabulary = frozenset(vocabulary)
        self.title_words = dict(title_words)
        #: Plan name as the wordings print it (lower case, without "(synthetic)") to plan code.
        self.plans = dict(plans)

    @classmethod
    def from_versions(cls, versions: Iterable[WordingVersion]) -> QueryTransformer:
        versions = list(versions)
        clauses = _clauses(versions)
        vocabulary = {
            w for c in clauses for part in _segments(f"{c.title}. {c.text}") for w in part
        }
        title_words: Counter[str] = Counter(
            w
            for c in clauses
            for part in _segments(_TITLE_CODE.sub("", c.title))
            for w in part
            if w not in STOP_WORDS
        )
        plans = {
            v.plan_name.replace("(synthetic)", "").strip().lower(): v.plan_code for v in versions
        }
        return cls(mine_initialisms(clauses), vocabulary, title_words, plans)

    def _defined_term(self, word: str) -> str | None:
        if len(word) < MIN_SHORT_FORM or word in self.vocabulary or word in STOP_WORDS:
            return None
        matches = [(n, t) for t, n in self.title_words.items() if t.startswith(word) and t != word]
        if not matches:
            return None
        return min(matches, key=lambda item: (-item[0], item[1]))[1]

    def expand(self, text: str) -> TransformedQuery:
        expansions: list[Expansion] = []
        out: list[str] = []
        position = 0
        found: list[tuple[int, int, Expansion]] = []
        for match in _INITIALISM.finditer(text):
            phrase = self.initialisms.get(match.group(1))
            if phrase is not None:
                expansion = Expansion(match.group(1), phrase, "initialism")
                found.append((match.start(), match.end(), expansion))
        for match in _QUERY_WORD.finditer(text):
            term = self._defined_term(match.group(1))
            if term is not None:
                expansion = Expansion(match.group(1), term, "defined term")
                found.append((match.start(), match.end(), expansion))
        for _, end, expansion in sorted(found, key=lambda item: item[0]):
            out.append(text[position:end])
            out.append(f" ({expansion.expansion})")
            position = end
            expansions.append(expansion)
        out.append(text[position:])
        return TransformedQuery(text, "".join(out), tuple(expansions), self.extract(text))

    def extract(self, text: str) -> QueryFilters:
        lowered = text.lower()
        plan_code = None
        for name in sorted(self.plans, key=len, reverse=True):
            if re.search(rf"\b{re.escape(name)}\b", lowered):
                plan_code = self.plans[name]
                break
        return QueryFilters(extract_policy_id(text), extract_date(text), plan_code)


def extract_policy_id(text: str) -> str | None:
    match = _POLICY.search(text)
    return match.group(0) if match else None


def extract_date(text: str) -> date | None:
    """The first date written as 2024-06-13, 13 June 2024 or June 13, 2024."""
    candidates: list[tuple[int, date]] = []
    for match in _ISO_DATE.finditer(text):
        try:
            candidates.append((match.start(), date(*map(int, match.groups()))))
        except ValueError:
            continue
    for match in _DAY_MONTH_YEAR.finditer(text):
        month = _MONTHS.get(match.group(2).lower())
        if month:
            try:
                candidates.append(
                    (match.start(), date(int(match.group(3)), month, int(match.group(1))))
                )
            except ValueError:
                continue
    for match in _MONTH_DAY_YEAR.finditer(text):
        month = _MONTHS.get(match.group(1).lower())
        if month:
            try:
                candidates.append(
                    (match.start(), date(int(match.group(3)), month, int(match.group(2))))
                )
            except ValueError:
                continue
    return min(candidates)[1] if candidates else None
