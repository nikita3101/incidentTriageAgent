"""Static map of the synthetic platform: services, owners, dependencies, external providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from ..schemas import Team

Criticality = Literal["core", "supporting", "internal"]


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    team: Team
    criticality: Criticality
    depends_on: tuple[str, ...] = ()
    external_providers: tuple[str, ...] = ()


SERVICES: dict[str, ServiceSpec] = {
    s.name: s
    for s in (
        ServiceSpec(
            "api-gateway", Team.NETWORKING, "core", depends_on=("auth-service", "checkout-service")
        ),
        ServiceSpec("auth-service", Team.IDENTITY, "core", external_providers=("smsflow",)),
        ServiceSpec(
            "checkout-service",
            Team.PAYMENTS,
            "core",
            depends_on=("auth-service", "inventory-service", "payments-service"),
        ),
        ServiceSpec(
            "payments-service", Team.PAYMENTS, "core", external_providers=("payco-gateway",)
        ),
        ServiceSpec("inventory-service", Team.PLATFORM, "supporting"),
        ServiceSpec(
            "reporting-pipeline",
            Team.DATA,
            "internal",
            depends_on=("inventory-service", "checkout-service"),
        ),
    )
}

PROVIDERS: dict[str, str] = {
    "payco-gateway": "Card payment processing provider",
    "smsflow": "SMS one-time-password delivery provider",
}


def get_service(name: str) -> ServiceSpec | None:
    return SERVICES.get(name.strip().lower())


def dependents(name: str) -> list[str]:
    return sorted(s.name for s in SERVICES.values() if name in s.depends_on)


def validate_catalog() -> None:
    """Raises ValueError if the catalog references unknown names or has a dependency cycle."""
    for s in SERVICES.values():
        for d in s.depends_on:
            if d not in SERVICES:
                raise ValueError(f"{s.name} depends on unknown service {d}")
        for p in s.external_providers:
            if p not in PROVIDERS:
                raise ValueError(f"{s.name} uses unknown provider {p}")

    visiting: set[str] = set()
    done: set[str] = set()

    def visit(name: str) -> None:
        if name in done:
            return
        if name in visiting:
            raise ValueError(f"dependency cycle through {name}")
        visiting.add(name)
        for d in SERVICES[name].depends_on:
            visit(d)
        visiting.discard(name)
        done.add(name)

    for name in SERVICES:
        visit(name)
