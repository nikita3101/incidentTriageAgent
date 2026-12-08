from triage.schemas import Team
from triage.world import catalog


def test_catalog_is_consistent_and_acyclic():
    catalog.validate_catalog()


def test_six_services_and_every_team_owns_something():
    assert len(catalog.SERVICES) == 6
    assert {s.team for s in catalog.SERVICES.values()} == set(Team)


def test_payments_owns_two_services_on_purpose():
    owned = [s.name for s in catalog.SERVICES.values() if s.team is Team.PAYMENTS]
    assert sorted(owned) == ["checkout-service", "payments-service"]


def test_dependents():
    assert catalog.dependents("auth-service") == ["api-gateway", "checkout-service"]
