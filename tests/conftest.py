from datetime import UTC, datetime, timedelta

import pytest

from triage.schemas import Alert
from triage.tools import ToolBox
from triage.world.models import ChangeRecord, ExternalStatus, LogLine, MetricAlert
from triage.world.noise import assemble_snapshot, build_background
from triage.world.runbooks import RunbookIndex

NOW = datetime(2026, 11, 15, 10, 0, tzinfo=UTC)


@pytest.fixture
def snapshot():
    logs, changes = build_background(seed=1, now=NOW)
    logs.append(
        LogLine(
            ts=NOW - timedelta(minutes=5),
            service="checkout-service",
            level="ERROR",
            message="call to auth-service failed: 401 token expired " + "x" * 300,
        )
    )
    changes.append(
        ChangeRecord(
            ts=NOW - timedelta(hours=2),
            service="checkout-service",
            kind="deploy",
            summary="deploy build-9999: unrelated refactor",
        )
    )
    metric_alerts = [
        MetricAlert(
            ts=NOW - timedelta(minutes=4),
            service="checkout-service",
            metric="error_rate",
            state="firing",
            description="error rate above 5% for 3 minutes",
        )
    ]
    external = [
        ExternalStatus(
            provider="payco-gateway",
            status="degraded",
            message="Elevated card authorisation latency",
            updated_at=NOW - timedelta(minutes=20),
        )
    ]
    alert = Alert(
        alert_id="a1",
        timestamp=NOW,
        service="checkout-service",
        title="Service Availability Disruption",
        description="Checkout requests failing",
    )
    return assemble_snapshot("inc-test", NOW, alert, logs, changes, metric_alerts, external)


@pytest.fixture
def toolbox(snapshot):
    return ToolBox(snapshot, RunbookIndex.load())


@pytest.fixture(scope="session")
def golden_results():
    from triage.golden.generate import generate

    return generate(None, RunbookIndex.load())
