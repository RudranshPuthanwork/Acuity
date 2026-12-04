import pytest

from acuity.render import Renderer


@pytest.fixture(scope="session")
def renderer():
    with Renderer() as r:
        yield r
