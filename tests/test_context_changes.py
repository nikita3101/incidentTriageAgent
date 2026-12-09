from triage.architectures.prompts import system_prompt, user_prompt
from triage.schemas import Alert
from triage.world.context import alert_with_context, build_attached_changes
from triage.world.runbooks import RunbookIndex


def test_attached_changes_lists_only_the_alerting_services_changes_newest_first(snapshot):
    text = build_attached_changes(snapshot)
    lines = text.splitlines()
    assert 1 <= len(lines) <= 10
    assert all(" on checkout-service:" in line for line in lines)
    assert any("unrelated refactor" in line for line in lines)
    ids = [line.split("]")[0].lstrip("[") for line in lines]
    assert ids == sorted(
        ids, key=lambda i: next(c.ts for c in snapshot.changes if c.id == i), reverse=True
    )


def test_attached_changes_show_how_long_before_the_alert(snapshot):
    planted = next(
        x for x in build_attached_changes(snapshot).splitlines() if "unrelated refactor" in x
    )
    assert "(2h00m before the alert)" in planted and "deploy on checkout-service" in planted


def test_attached_changes_respect_window_and_limit(snapshot):
    assert "unrelated refactor" not in build_attached_changes(snapshot, hours=1)
    assert len(build_attached_changes(snapshot, limit=1).splitlines()) == 1


def test_alert_with_context_adds_both_fields_and_keeps_the_original_empty(snapshot):
    alert = alert_with_context(snapshot)
    assert alert.attached_logs and alert.attached_changes
    assert snapshot.alert.attached_changes == "" and Alert.model_validate(
        snapshot.alert.model_dump()
    )


def test_every_golden_alert_context_is_deterministic(golden_results):
    for _, snap in golden_results:
        assert build_attached_changes(snap) == build_attached_changes(snap)


def test_cause_change_is_visible_only_when_the_alert_is_on_the_changed_service(golden_results):
    """The contract gives A the alerting service's own changes, nothing more."""
    for case, snap in golden_results:
        m = next((m for m in case.milestones if m.id == "change"), None)
        if m is None:
            continue
        needle = m.paths[0].needles[0].strip('"')
        visible = needle in build_attached_changes(snap)
        assert visible == (snap.alert.service == m.paths[0].service)


def test_prompt_shows_changes_and_explains_how_to_cite_them(snapshot):
    alert = alert_with_context(snapshot)
    user = user_prompt(alert, ["RB-01"], RunbookIndex.load())
    assert "## Recent changes to checkout-service" in user and "unrelated refactor" in user
    system = system_prompt()
    assert 'source "change"' in system and "own recent deploys and config edits" in system
