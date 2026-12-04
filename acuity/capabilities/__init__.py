"""Capability registry. Add new capabilities here (see CLAUDE.md, "Adding a capability")."""
from acuity.capabilities.base import Capability
from acuity.capabilities.counting import Counting
from acuity.capabilities.gauge import Gauge

REGISTRY: dict[str, type[Capability]] = {
    "gauge": Gauge,
    "counting": Counting,
}


def get(name: str) -> Capability:
    return REGISTRY[name]()
