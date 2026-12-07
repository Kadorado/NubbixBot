"""Política de reintentos con backoff exponencial + jitter.

Solo se reintentan errores TRANSITORIOS. Los SDKs de OpenAI/Anthropic también
reintentan por su cuenta; los configuramos con max_retries=0 para que esta sea la
única política y podamos contar los intentos en las métricas.
"""
from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3        # intentos totales (1 original + 2 reintentos)
    base_delay_s: float = 0.5
    max_delay_s: float = 8.0

    def delay_for(self, attempt: int) -> float:
        """Espera antes del intento `attempt + 1` (attempt empieza en 1).

        0.5s, 1s, 2s, 4s... con un jitter de ±25% para no sincronizar reintentos
        de muchos clientes contra un proveedor ya saturado.
        """
        delay = min(self.base_delay_s * (2 ** (attempt - 1)), self.max_delay_s)
        return delay * random.uniform(0.75, 1.25)
