from datetime import date

from app import RateLimiter


def test_identifier_limit_and_hash_do_not_store_plain_identifier() -> None:
    limiter = RateLimiter(daily_limit=5, identifier_limit=2)
    identifier = "198.51.100.8"
    day = date(2026, 12, 14)

    assert limiter.reserve(identifier, day)[0]
    assert limiter.reserve(identifier, day)[0]
    allowed, message = limiter.reserve(identifier, day)

    assert not allowed
    assert "10 questions" in message
    assert identifier not in limiter._identifier_counts
    assert limiter.hash_identifier(identifier) != identifier


def test_daily_limit_resets_on_new_day() -> None:
    limiter = RateLimiter(daily_limit=2, identifier_limit=10)
    day_one = date(2026, 12, 14)

    assert limiter.reserve("one", day_one)[0]
    assert limiter.reserve("two", day_one)[0]
    assert not limiter.reserve("three", day_one)[0]
    assert limiter.reserve("three", date(2026, 12, 15))[0]
