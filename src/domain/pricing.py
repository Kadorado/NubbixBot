"""Cálculo de costo. Función pura: mismos tokens + mismos precios = mismo costo."""
from __future__ import annotations

from dataclasses import dataclass

from src.domain.models import TokenUsage

TOKENS_PER_MTOK = 1_000_000


@dataclass(frozen=True)
class ModelPrice:
    input_per_mtok: float   # USD por 1M tokens de entrada
    output_per_mtok: float  # USD por 1M tokens de salida


def estimate_cost_usd(usage: TokenUsage, price: ModelPrice) -> float:
    cost = (
        usage.prompt_tokens * price.input_per_mtok
        + usage.completion_tokens * price.output_per_mtok
    ) / TOKENS_PER_MTOK
    return round(cost, 8)
