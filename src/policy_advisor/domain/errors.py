"""Domain errors. The API layer maps each one to an RFC 9457 problem type."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for errors the service reports to callers."""


class PolicyNotFound(DomainError):
    pass


class NotInForce(DomainError):
    """No policy term (and no grace gap after one) contains the requested date."""


class NoWordingInForce(DomainError):
    """No stored wording version of the plan was in force when the term started."""


class DecisionNotFound(DomainError):
    pass


class WordingConflict(DomainError):
    """A different document was already stored under this wording id. Versions are immutable."""


class VersionOutOfOrder(DomainError):
    """A new version must take effect after every stored version of the same plan.

    Publishing a version back-dated between existing versions would change which wording
    governs terms that already started.
    """


class EndorsementConflict(DomainError):
    """A different endorsement was already stored under this endorsement id."""


class InvalidEndorsement(DomainError):
    """The endorsement does not fit the wording it amends."""


class AuditNotReplayable(DomainError):
    """The stored audit record no longer forms a valid claim, so it cannot be re-run."""
