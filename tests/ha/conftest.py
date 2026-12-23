"""Make Home Assistant's test config find custom_components/pring in this repo."""
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]


@pytest.fixture(autouse=True)
def _enable(hass, enable_custom_integrations):
    import custom_components
    ours = str(REPO / "custom_components")
    if ours not in list(custom_components.__path__):
        custom_components.__path__.append(ours)
    sys.path_importer_cache.clear()
    yield
