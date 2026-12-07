"""Errores del dominio. Los adapters traducen las excepciones de cada SDK a estas.

La distinción clave es transitorio vs. permanente:
- Transitorio (429, 5xx, timeout, red): vale la pena reintentar con backoff.
- Permanente (clave inválida, request mal formado, modelo inexistente): reintentar
  solo gasta tiempo; hay que fallar rápido y avisar.
"""


class ProviderError(Exception):
    """Base de todos los errores de proveedor."""

    def __init__(self, message: str, *, provider: str, status_code: int | None = None):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class TransientProviderError(ProviderError):
    """Error recuperable: se reintenta."""


class PermanentProviderError(ProviderError):
    """Error no recuperable: no se reintenta."""


class ProviderConfigError(Exception):
    """Falta configuración (p.ej. API key) o el proveedor no existe."""
