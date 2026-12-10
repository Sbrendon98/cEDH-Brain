import email.message

import pytest

from cedh_brain.fetch import MAX_RETRY_SECONDS, retry_delay


def headers(value=None):
    message = email.message.Message()
    if value is not None:
        message["Retry-After"] = value
    return message


@pytest.mark.parametrize(
    "value, floor, expected",
    [
        ("0", 0, 0.0),
        ("0.5", 0, 0.5),
        ("0", None, 60.0),
        ("0.5", None, 60.0),
        ("0", 5, 5.0),
        ("90", None, 90.0),
        ("-1", 0, 60.0),
        ("-0.5", 0, 60.0),
        ("-1", None, 60.0),
        ("soon", 0, 60.0),
        ("nan", 0, 60.0),
        ("inf", 0, 60.0),
        ("100000", 0, MAX_RETRY_SECONDS),
    ],
)
def test_retry_delay(value, floor, expected):
    assert retry_delay(headers(value), 60.0, floor=floor) == expected


def test_no_retry_after_is_the_fallback_even_when_the_floor_is_zero():
    assert retry_delay(headers(), 60.0, floor=0) == 60.0
    assert retry_delay(None, 60.0, floor=0) == 60.0
