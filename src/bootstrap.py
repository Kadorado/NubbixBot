"""Composition root: el único lugar que conoce a todos los adapters y los conecta.

Inyección de dependencias manual, sin contenedor DI: alcanza y se lee en un minuto.
"""
from __future__ import annotations

from src.adapters.config.pricing_yaml import YamlPricingTable
from src.adapters.metrics.jsonl_sink import JsonlMetricsSink
from src.adapters.prompts.yaml_repository import YamlPromptRepository
from src.application.llm_gateway import LLMGateway
from src.application.retry import RetryPolicy
from src.application.triage_service import TriageService
from src.config import Settings
from src.domain.errors import ProviderConfigError
from src.domain.ports import LLMProvider, MetricsSink, Moderator

SUPPORTED_PROVIDERS = ("mock", "openai", "anthropic")


def build_provider(name: str, settings: Settings) -> LLMProvider:
    # Imports perezosos: el mock funciona aunque no estén instalados los SDKs reales.
    if name == "mock":
        from src.adapters.llm.mock_provider import MockProvider
        return MockProvider(
            latency_s=settings.mock_latency_s,
            fail_first_n=settings.mock_fail_first_n,
            invalid_output_first_n=settings.mock_invalid_output_first_n,
        )
    if name == "openai":
        from src.adapters.llm.openai_provider import OpenAIProvider
        return OpenAIProvider(settings.openai_api_key, settings.openai_model, settings.timeout_s,
                              base_url=settings.openai_base_url,
                              reasoning_effort=settings.openai_reasoning_effort)
    if name == "anthropic":
        from src.adapters.llm.anthropic_provider import AnthropicProvider
        return AnthropicProvider(settings.anthropic_api_key, settings.anthropic_model, settings.timeout_s,
                                 base_url=settings.anthropic_base_url)
    raise ProviderConfigError(f"Proveedor desconocido: {name!r}. Opciones: {', '.join(SUPPORTED_PROVIDERS)}")


def build_moderator(settings: Settings) -> Moderator | None:
    choice = settings.moderation_provider
    if choice == "auto":
        choice = "openai" if settings.openai_api_key else "local"
    if choice == "none":
        return None
    if choice == "local":
        from src.adapters.moderation.local_moderator import LocalModerator
        return LocalModerator()
    if choice == "openai":
        from src.adapters.moderation.openai_moderator import OpenAIModerator
        return OpenAIModerator(settings.openai_api_key, timeout_s=settings.timeout_s,
                               base_url=settings.openai_base_url)
    raise ProviderConfigError(f"MODERATION_PROVIDER desconocido: {choice!r}. Opciones: auto, openai, local, none")


def build_prompt_repository(settings: Settings) -> YamlPromptRepository:
    return YamlPromptRepository(settings.prompts_dir, settings.taxonomy_path)


def build_triage_service(
    settings: Settings,
    provider_name: str | None = None,
    prompt_id: str | None = None,
    guardrails_enabled: bool | None = None,
    metrics: MetricsSink | None = None,
) -> TriageService:
    metrics = metrics or JsonlMetricsSink(settings.metrics_path)  # mismo archivo para llm_call y triage_request
    return TriageService(
        gateway=build_gateway(settings, provider_name, metrics),
        prompts=build_prompt_repository(settings),
        metrics=metrics,
        prompt_id=prompt_id or settings.prompt_id,
        max_output_tokens=settings.max_output_tokens,
        max_parse_attempts=settings.parse_max_attempts,
        guardrails_enabled=settings.guardrails_enabled if guardrails_enabled is None else guardrails_enabled,
        moderator=build_moderator(settings),
    )


def build_gateway(
    settings: Settings, provider_name: str | None = None, metrics: MetricsSink | None = None
) -> LLMGateway:
    provider = build_provider(provider_name or settings.llm_provider, settings)
    pricing = YamlPricingTable(settings.pricing_path)
    return LLMGateway(
        provider=provider,
        price_lookup=pricing.lookup,
        metrics=metrics or JsonlMetricsSink(settings.metrics_path),
        retry_policy=RetryPolicy(
            max_attempts=settings.max_attempts,
            base_delay_s=settings.retry_base_delay_s,
        ),
    )
