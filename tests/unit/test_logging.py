"""JSON log lines carry the request id; registered filters see every logger's records."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Iterator

import pytest

from policy_advisor.logging import configure_logging, request_id_var


@pytest.fixture
def stream() -> Iterator[io.StringIO]:
    buffer = io.StringIO()
    handler = configure_logging("INFO", stream=buffer)
    yield buffer
    logging.getLogger().removeHandler(handler)


def test_records_are_json_with_the_request_id_and_extras(stream: io.StringIO) -> None:
    token = request_id_var.set("req-42")
    try:
        logging.getLogger("policy_advisor.test").info("hello", extra={"policy_id": "P-2207"})
    finally:
        request_id_var.reset(token)
    record = json.loads(stream.getvalue().splitlines()[-1])
    assert record["message"] == "hello"
    assert record["request_id"] == "req-42"
    assert record["policy_id"] == "P-2207"
    assert record["level"] == "INFO"


def test_a_registered_filter_sees_records_from_child_loggers() -> None:
    class Mask(logging.Filter):
        def filter(self, record: logging.LogRecord) -> bool:
            record.msg = str(record.msg).replace("secret", "[masked]")
            return True

    buffer = io.StringIO()
    handler = configure_logging("INFO", filters=[Mask()], stream=buffer)
    try:
        logging.getLogger("policy_advisor.deep.child").warning("a secret value")
    finally:
        logging.getLogger().removeHandler(handler)
        for log_filter in list(logging.getLogger().filters):
            logging.getLogger().removeFilter(log_filter)
    assert json.loads(buffer.getvalue().splitlines()[-1])["message"] == "a [masked] value"
