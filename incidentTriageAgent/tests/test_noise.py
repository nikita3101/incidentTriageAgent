from collections import Counter
from datetime import UTC, datetime

from triage.world.noise import build_background

NOW = datetime(2026, 11, 15, 10, 0, tzinfo=UTC)


def _sig(logs):
    return [(x.ts, x.service, x.message) for x in logs]


def test_same_seed_same_world():
    a_logs, a_changes = build_background(7, NOW)
    b_logs, b_changes = build_background(7, NOW)
    assert _sig(a_logs) == _sig(b_logs)
    assert [(c.ts, c.summary) for c in a_changes] == [(c.ts, c.summary) for c in b_changes]


def test_different_seed_different_world():
    assert _sig(build_background(1, NOW)[0]) != _sig(build_background(2, NOW)[0])


def test_mostly_info_and_no_causes_named():
    logs, _ = build_background(3, NOW)
    levels = Counter(x.level for x in logs)
    assert levels["INFO"] / len(logs) > 0.85
    assert "ERROR" not in levels
    banned = ("deploy", "expired", "outage", "root cause", "misconfig")
    assert not any(b in x.message.lower() for x in logs for b in banned)


def test_every_service_has_logs():
    logs, _ = build_background(4, NOW)
    assert len({x.service for x in logs}) == 6
