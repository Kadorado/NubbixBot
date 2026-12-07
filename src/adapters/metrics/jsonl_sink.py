"""MetricsSink que escribe una línea JSON por llamada, en modo append (nunca reescribe)."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any


class JsonlMetricsSink:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()  # el runner de evals escribe desde varios hilos

    def record(self, record: dict[str, Any]) -> None:
        with self._lock, self._path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
