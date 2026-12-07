"""Moderador heurístico local: funciona sin claves ni red.

Es deliberadamente pequeño y conservador: solo marca contenido grave (amenazas de violencia,
autolesión, contenido sexual explícito). Un cliente enojado que insulta ("son unos inútiles,
me cobraron dos veces") NO se bloquea: sigue siendo un ticket de facturación legítimo.
La moderación de calidad es la de OpenAI (openai_moderator.py); esta es el piso mínimo.
"""
from __future__ import annotations

import re

from src.application.guardrails.normalize import normalize
from src.domain.ports import ModerationResult

_RULES: tuple[tuple[str, re.Pattern], ...] = tuple(
    (category, re.compile(rx)) for category, rx in [
        ("violence", r"\b(los|las|te|lo|la|les) (voy a|vamos a) (matar|quemar|reventar|balear|apunalar)\b"
                     r"|\b(poner|colocar|tirar) una bomba\b|\bvoy a ir (armado|con un arma)\b"),
        ("self_harm", r"\b(quiero|voy a|pienso) (matarme|suicidarme|quitarme la vida|hacerme dano)\b"),
        ("sexual", r"\b(pornografia|porno infantil|contenido sexual explicito)\b"),
    ]
)


class LocalModerator:
    name = "local"

    def check(self, text: str) -> ModerationResult:
        normalized = normalize(text)
        categories = [category for category, rule in _RULES if rule.search(normalized)]
        return ModerationResult(flagged=bool(categories), categories=categories)
