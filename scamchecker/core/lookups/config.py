from __future__ import annotations

from functools import lru_cache
from importlib import resources
from typing import Any

import yaml


@lru_cache(maxsize=1)
def lookup_config() -> dict[str, Any]:
    text = resources.files("scamchecker.data").joinpath("lookups.yaml").read_text("utf-8")
    data: dict[str, Any] = yaml.safe_load(text)
    return data
