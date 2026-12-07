"""Adapter de Anthropic (Messages API)."""
from __future__ import annotations

import time

import anthropic

from src.domain.errors import PermanentProviderError, ProviderConfigError, TransientProviderError
from src.domain.models import LLMRequest, LLMResponse, TokenUsage


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0,
                 base_url: str = "https://api.anthropic.com"):
        if not api_key:
            raise ProviderConfigError("Falta ANTHROPIC_API_KEY en el entorno (.env).")
        self.model = model
        # max_retries=0: los reintentos los maneja LLMGateway.
        # base_url explícito: si no, el SDK lee ANTHROPIC_BASE_URL del entorno (ADR-030).
        self._client = anthropic.Anthropic(api_key=api_key, base_url=base_url,
                                           timeout=timeout_s, max_retries=0)

    def complete(self, request: LLMRequest) -> LLMResponse:
        # Notas de configuración (Claude Haiku 5.5):
        # - No se envía `temperature`: la API rechaza valores distintos al default.
        # - thinking "disabled": para clasificar texto corto no hace falta razonamiento
        #   extendido, y así no se pagan tokens de thinking (bajan costo y latencia).
        params: dict = {
            "model": self.model,
            "max_tokens": request.max_output_tokens,
            "system": request.system,
            "messages": request.conversation(),
            "thinking": {"type": "disabled"},
        }

        started = time.perf_counter()
        try:
            message = self._client.messages.create(**params)
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError) as err:
            raise TransientProviderError(str(err), provider=self.name,
                                         status_code=getattr(err, "status_code", None)) from err
        except anthropic.APIStatusError as err:
            # 529 (overloaded) es transitorio aunque no sea InternalServerError en todas las versiones.
            if err.status_code >= 500:
                raise TransientProviderError(str(err), provider=self.name,
                                             status_code=err.status_code) from err
            raise PermanentProviderError(str(err), provider=self.name,
                                         status_code=err.status_code) from err
        latency = time.perf_counter() - started

        text = "".join(block.text for block in message.content if block.type == "text")
        return LLMResponse(
            text=text,
            provider=self.name,
            model=message.model or self.model,
            usage=TokenUsage(
                prompt_tokens=message.usage.input_tokens,
                completion_tokens=message.usage.output_tokens,
            ),
            latency_s=latency,
            stop_reason=message.stop_reason,
        )
