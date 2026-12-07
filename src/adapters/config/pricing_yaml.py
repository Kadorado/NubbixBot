"""Carga config/pricing.yaml y expone una función de búsqueda de precios."""
from __future__ import annotations

from pathlib import Path

import yaml

from src.domain.pricing import ModelPrice


class YamlPricingTable:
    def __init__(self, path: str | Path):
        raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        self._prices: dict[tuple[str, str], ModelPrice] = {
            (provider, model): ModelPrice(
                input_per_mtok=float(entry["input_per_mtok"]),
                output_per_mtok=float(entry["output_per_mtok"]),
            )
            for provider, models in raw.items()
            for model, entry in (models or {}).items()
        }

    def lookup(self, provider: str, model: str) -> ModelPrice | None:
        return self._prices.get((provider, model))
