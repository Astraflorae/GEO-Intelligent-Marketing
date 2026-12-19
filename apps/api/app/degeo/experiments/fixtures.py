from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DATA = Path(__file__).resolve().parent / "data" / "labeled.json"


def load_labeled() -> list[dict[str, Any]]:
    return json.loads(DATA.read_text(encoding="utf-8"))
