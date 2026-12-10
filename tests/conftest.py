import os

import pytest


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if os.environ.get("SCAMCHECKER_LIVE_TESTS") == "1":
        return
    skip = pytest.mark.skip(reason="live test: set SCAMCHECKER_LIVE_TESTS=1 and real API keys")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
