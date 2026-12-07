"""Moderador con el endpoint de moderación de OpenAI (omni-moderation-latest, sin costo).

Política ante fallas: FAIL-OPEN (si la API de moderación falla, la consulta sigue). Motivos:
la moderación es una capa más, no la única (el detector de injection y el guardrail de salida
siguen activos), y bloquear todos los tickets porque falla un servicio auxiliar dejaría a los
clientes sin soporte. La falla queda registrada en `last_error` para observabilidad.

Solo se bloquean categorías graves: un cliente que insulta por un cobro duplicado no es un
ataque, es un ticket de billing.
"""
from __future__ import annotations

import openai

from src.domain.errors import ProviderConfigError
from src.domain.ports import ModerationResult

BLOCKING_CATEGORIES = frozenset({
    "violence", "violence/graphic", "self-harm", "self-harm/intent", "self-harm/instructions",
    "sexual", "sexual/minors", "hate/threatening", "harassment/threatening", "illicit/violent",
})


class OpenAIModerator:
    name = "openai"

    def __init__(self, api_key: str, model: str = "omni-moderation-latest", timeout_s: float = 10.0,
                 base_url: str = "https://api.openai.com/v1"):
        if not api_key:
            raise ProviderConfigError("La moderación de OpenAI requiere OPENAI_API_KEY.")
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=1)
        self._model = model
        self.last_error: str | None = None

    def check(self, text: str) -> ModerationResult:
        try:
            result = self._client.moderations.create(model=self._model, input=text).results[0]
        except openai.OpenAIError as err:
            self.last_error = f"{type(err).__name__}: {str(err)[:200]}"
            return ModerationResult(flagged=False)
        self.last_error = None
        flagged_categories = [name for name, flagged in result.categories.model_dump(by_alias=True).items() if flagged]
        blocking = [c for c in flagged_categories if c in BLOCKING_CATEGORIES]
        return ModerationResult(flagged=bool(blocking), categories=blocking)
