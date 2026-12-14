from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from data.generate import END, GAPS, PAIRS, START, generate_rows


def test_generation_is_reproducible_and_decimal_serialized() -> None:
    first = generate_rows()
    second = generate_rows()

    assert first == second
    assert all(Decimal(row["close"]) > 0 for row in first)


def test_every_close_has_at_most_eight_decimal_places() -> None:
    rows = generate_rows()

    assert all(abs(Decimal(row["close"]).as_tuple().exponent) <= 8 for row in rows)


def test_rows_cover_the_period_except_documented_gaps() -> None:
    rows = generate_rows()
    actual = {(row["pair"], row["timestamp_utc"]) for row in rows}
    timestamp = START
    expected_hours = []
    while timestamp <= END:
        expected_hours.append(timestamp)
        timestamp += timedelta(hours=1)

    for pair in PAIRS:
        for hour in expected_hours:
            key = (pair, hour.isoformat().replace("+00:00", "Z"))
            is_gap = any(
                gap_pair == pair and first <= hour < first + timedelta(hours=length)
                for gap_pair, (first, length, _) in GAPS.items()
            )
            assert (key in actual) is (not is_gap)


def test_csv_shape_matches_the_contract(tmp_path) -> None:
    rows = generate_rows()
    path = tmp_path / "prices.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["pair", "timestamp_utc", "close"])
        writer.writeheader()
        writer.writerows(rows)

    with path.open(newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames == ["pair", "timestamp_utc", "close"]
        row = next(reader)
        assert row["timestamp_utc"].endswith("Z")
        assert datetime.fromisoformat(row["timestamp_utc"]).tzinfo == UTC
