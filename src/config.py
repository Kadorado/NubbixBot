"""Settings leídos de variables de entorno (.env). Las claves NUNCA se hardcodean."""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


def _float(name: str, default: float) -> float:
    return float(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    openai_api_key: str
    openai_model: str
    openai_base_url: str
    openai_reasoning_effort: str
    anthropic_api_key: str
    anthropic_model: str
    anthropic_base_url: str
    max_output_tokens: int
    timeout_s: float
    max_attempts: int
    retry_base_delay_s: float
    parse_max_attempts: int
    guardrails_enabled: bool
    moderation_provider: str
    mock_fail_first_n: int
    mock_invalid_output_first_n: int
    mock_latency_s: float
    metrics_path: str
    pricing_path: str
    prompt_id: str
    prompts_dir: str
    taxonomy_path: str

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv()  # no pisa variables ya exportadas en el shell
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "mock"),
            openai_api_key=os.getenv("OPENAI_API_KEY", ""),
            # Modelo y endpoint usan nombres PROPIOS del proyecto (prefijo LLM_), no los que leen los
            # SDKs (ANTHROPIC_MODEL, ANTHROPIC_BASE_URL...): otras herramientas los definen en el
            # entorno (p.ej. Claude Code) y secuestrarían la configuración. Ver ADR-030.
            openai_model=os.getenv("LLM_OPENAI_MODEL", "gpt-5-mini"),
            openai_base_url=os.getenv("LLM_OPENAI_BASE_URL", "https://api.openai.com/v1"),
            # minimal = sin tokens de razonamiento (equivalente a thinking desactivado en Anthropic).
            # Vacío = no enviar el parámetro (para modelos que no lo soportan).
            openai_reasoning_effort=os.getenv("LLM_OPENAI_REASONING_EFFORT", "minimal"),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY", ""),
            anthropic_model=os.getenv("LLM_ANTHROPIC_MODEL", "claude-haiku-5-5"),
            anthropic_base_url=os.getenv("LLM_ANTHROPIC_BASE_URL", "https://api.anthropic.com"),
            max_output_tokens=_int("LLM_MAX_OUTPUT_TOKENS", 600),
            timeout_s=_float("LLM_TIMEOUT_S", 30.0),
            max_attempts=_int("LLM_MAX_ATTEMPTS", 3),
            retry_base_delay_s=_float("LLM_RETRY_BASE_DELAY_S", 0.5),
            # Intentos totales para obtener una salida que cumpla el contrato (1 + 2 reparaciones).
            parse_max_attempts=_int("PARSE_MAX_ATTEMPTS", 3),
            guardrails_enabled=os.getenv("GUARDRAILS_ENABLED", "true").lower() in ("1", "true", "yes"),
            # auto = OpenAI si hay OPENAI_API_KEY, si no la heurística local. Opciones: auto|openai|local|none
            moderation_provider=os.getenv("MODERATION_PROVIDER", "auto"),
            mock_fail_first_n=_int("MOCK_FAIL_FIRST_N", 0),
            mock_invalid_output_first_n=_int("MOCK_INVALID_OUTPUT_FIRST_N", 0),
            mock_latency_s=_float("MOCK_LATENCY_S", 0.05),
            metrics_path=os.getenv("METRICS_PATH", "data/metrics.jsonl"),
            pricing_path=os.getenv("PRICING_PATH", "config/pricing.yaml"),
            # Elegida con los evals reales (ADR-016): empate en calidad, v3 resiste mejor los ataques.
            prompt_id=os.getenv("PROMPT_VERSION", "v3_few_shot_guarded"),
            prompts_dir=os.getenv("PROMPTS_DIR", "prompts"),
            taxonomy_path=os.getenv("TAXONOMY_PATH", "config/taxonomy.yaml"),
        )
