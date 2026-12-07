"""Adapter de OpenAI (Chat Completions API)."""
from __future__ import annotations

import time

import openai

from src.domain.errors import PermanentProviderError, ProviderConfigError, TransientProviderError
from src.domain.models import LLMRequest, LLMResponse, TokenUsage


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, model: str, timeout_s: float = 30.0,
                 base_url: str = "https://api.openai.com/v1", reasoning_effort: str = "minimal"):
        if not api_key:
            raise ProviderConfigError("Falta OPENAI_API_KEY en el entorno (.env).")
        self.model = model
        self._reasoning_effort = reasoning_effort
        # max_retries=0: los reintentos los maneja LLMGateway (una sola política, intentos medibles).
        # base_url explícito: si no, el SDK lee OPENAI_BASE_URL del entorno (ADR-030).
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=timeout_s, max_retries=0)

    def complete(self, request: LLMRequest) -> LLMResponse:
        params: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": request.system}, *request.conversation()],
            "max_completion_tokens": request.max_output_tokens,
        }
        if request.temperature is not None:
            params["temperature"] = request.temperature
        # gpt-5-mini razona por defecto: medido en la primera prueba real, ~350 tokens de razonamiento
        # por ticket (3.7x el costo y 2x la latencia de Haiku). "minimal" los lleva a 0 (ADR-008).
        if self._reasoning_effort:
            params["reasoning_effort"] = self._reasoning_effort

        started = time.perf_counter()
        try:
            completion = self._client.chat.completions.create(**params)
        except (openai.RateLimitError, openai.InternalServerError, openai.APIConnectionError) as err:
            # APITimeoutError es subclase de APIConnectionError → también transitorio.
            raise TransientProviderError(str(err), provider=self.name,
                                         status_code=getattr(err, "status_code", None)) from err
        except openai.APIStatusError as err:
            # 400/401/403/404/422...: reintentar no lo arregla.
            raise PermanentProviderError(str(err), provider=self.name,
                                         status_code=err.status_code) from err
        latency = time.perf_counter() - started

        choice = completion.choices[0]
        usage = completion.usage
        return LLMResponse(
            text=choice.message.content or "",
            provider=self.name,
            model=completion.model or self.model,
            usage=TokenUsage(
                prompt_tokens=usage.prompt_tokens if usage else 0,
                completion_tokens=usage.completion_tokens if usage else 0,
            ),
            latency_s=latency,
            stop_reason=choice.finish_reason,
        )
