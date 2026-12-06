"""Capability registry. Add new capabilities here (each needs tests and at least two mutants in acuity/mutation.py)."""
from acuity.capabilities.arrows import Arrows
from acuity.capabilities.base import Capability
from acuity.capabilities.counting import Counting
from acuity.capabilities.gauge import Gauge
from acuity.capabilities.screens import ScreenState, ScreenTable

REGISTRY: dict[str, type[Capability]] = {
    "gauge": Gauge,
    "counting": Counting,
    "arrows": Arrows,
    "screen_table": ScreenTable,
    "screen_state": ScreenState,
}


def get(name: str) -> Capability:
    return REGISTRY[name]()
