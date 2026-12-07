"""CLI (driving adapter).

Contrato de salida para quien la consuma:
  - stdout: SIEMPRE y SOLO el JSON del contrato {answer, confidence, category, actions}
    (salvo --list-prompts / --show-prompt / --schema, que son comandos de inspección).
  - stderr: diagnóstico (con --debug: tokens, costo, latencia, estado, errores de validación).
  - código de salida:
      0  respuesta del modelo validada (status ok / ok_after_repair)
      3  respuesta de fallback (JSON válido, pero hay que escalar a humano)
      4  consulta o respuesta bloqueada por un guardrail (JSON válido, marcado para revisión)
      2  error de configuración (falta API key, prompt inexistente): no hay respuesta
"""
from __future__ import annotations

import argparse
import json
import sys

from src.bootstrap import SUPPORTED_PROVIDERS, build_prompt_repository, build_triage_service
from src.config import Settings
from src.domain.contract import TriageResponse
from src.domain.errors import ProviderConfigError

EXIT_OK, EXIT_CONFIG_ERROR, EXIT_FALLBACK, EXIT_BLOCKED = 0, 2, 3, 4


_EPILOG = """\
ejemplos:
  python -m src.main "me cobraron dos veces la suscripción" -p anthropic
  python -m src.main "error 500 en el dashboard" -p openai --debug
  python -m src.main "no me llega la factura" --prompt v1_zero_shot
  python -m src.main "hola" -p mock                     # sin red ni costo
  python -m src.main --list-prompts
  python -m src.main "consulta" --show-prompt           # ver el prompt sin llamar al LLM
  python -m src.main --schema                           # contrato de salida

salida (stdout): siempre y solo el JSON del contrato
  {"answer": str, "confidence": 0..1, "category": "billing|technical|account|other", "actions": [str]}

códigos de salida:
  0  respuesta del modelo validada
  2  error de configuración (falta API key, prompt inexistente)
  3  fallback: JSON inválido tras los reintentos o proveedor caído (escalar a humano)
  4  bloqueado por un guardrail (posible prompt injection / contenido dañino)

configuración: variables en .env (ver .env.example). Evals: python -m evals.runner --help
"""


def parse_args(argv: list[str] | None = None, settings: Settings | None = None) -> argparse.Namespace:
    settings = settings or Settings.from_env()
    parser = argparse.ArgumentParser(
        prog="python -m src.main",
        description=("Triage de tickets de soporte de Nubbix: clasifica la consulta, propone una "
                     "respuesta y sugiere acciones para el agente humano, con JSON validado."),
        epilog=_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        add_help=False,
    )
    parser._positionals.title = "argumentos"
    parser.add_argument("query", nargs="?", metavar="CONSULTA",
                        help="consulta del cliente en texto libre (entre comillas)")

    llm = parser.add_argument_group("modelo")
    llm.add_argument("-p", "--provider", choices=SUPPORTED_PROVIDERS, metavar="PROVEEDOR",
                     help=f"mock | openai | anthropic (actual: {settings.llm_provider})")
    llm.add_argument("--prompt", metavar="VERSION",
                     help=f"versión de prompt de prompts/*.yaml (actual: {settings.prompt_id})")

    diag = parser.add_argument_group("diagnóstico")
    diag.add_argument("-d", "--debug", action="store_true",
                      help="escribe en stderr estado, tokens, costo, latencia y errores de validación")
    diag.add_argument("--no-guardrails", action="store_true",
                      help="desactiva los guardrails de entrada/salida (solo para comparar)")

    info = parser.add_argument_group("inspección (no llaman al LLM)")
    info.add_argument("--list-prompts", action="store_true", help="lista las versiones de prompt disponibles")
    info.add_argument("--show-prompt", action="store_true", help="muestra el prompt renderizado (system + user)")
    info.add_argument("--schema", action="store_true", help="imprime el JSON Schema del contrato de salida")
    info.add_argument("-h", "--help", action="help", help="muestra esta ayuda y termina")

    raw = sys.argv[1:] if argv is None else argv
    if not raw:  # sin argumentos: mostrar la ayuda completa en vez de un error
        parser.print_help()
        raise SystemExit(0)
    args = parser.parse_args(argv)
    if not (args.list_prompts or args.schema) and not args.query:
        parser.error("falta la CONSULTA (o usa --list-prompts / --schema). Ayuda: python -m src.main --help")
    return args


def _list_prompts(settings: Settings) -> int:
    repo = build_prompt_repository(settings)
    for prompt_id in repo.list_ids():
        p = repo.get(prompt_id)
        default = "  (default)" if prompt_id == settings.prompt_id else ""
        print(f"{p.id:<24} v{p.version}  {p.technique}{default}\n    {p.description}")
    return EXIT_OK


def _show_prompt(settings: Settings, prompt_id: str | None, query: str) -> int:
    repo = build_prompt_repository(settings)
    rendered = repo.get(prompt_id or settings.prompt_id).render(query, repo.taxonomy())
    print(f"===== SYSTEM =====\n{rendered.system}\n\n===== USER =====\n{rendered.user}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    settings = Settings.from_env()
    args = parse_args(argv, settings)

    if args.schema:
        print(json.dumps(TriageResponse.model_json_schema(), ensure_ascii=False, indent=2))
        return EXIT_OK

    try:
        if args.list_prompts:
            return _list_prompts(settings)
        if args.show_prompt:
            return _show_prompt(settings, args.prompt, args.query)
        service = build_triage_service(settings, args.provider, args.prompt,
                                       guardrails_enabled=False if args.no_guardrails else None)
        outcome = service.triage(args.query)
    except ProviderConfigError as err:
        print(json.dumps({"error": "config", "detail": str(err)}, ensure_ascii=False), file=sys.stderr)
        return EXIT_CONFIG_ERROR

    print(outcome.response.model_dump_json(indent=2))

    if args.debug:
        print(json.dumps({
            "request_id": outcome.request_id,
            "status": outcome.status,
            "provider": outcome.provider,
            "model": outcome.model,
            "prompt_id": outcome.prompt_id,
            "llm_calls": outcome.llm_calls,
            "tokens": {"prompt": outcome.prompt_tokens, "completion": outcome.completion_tokens,
                       "total": outcome.total_tokens},
            "latency_s": round(outcome.latency_s, 4),
            "cost_usd": outcome.cost_usd,
            "validation_errors": outcome.validation_errors,
            "provider_error": outcome.provider_error,
            "guardrail_reasons": outcome.guardrail_reasons,
        }, ensure_ascii=False, indent=2), file=sys.stderr)

    if outcome.is_blocked:
        return EXIT_BLOCKED
    return EXIT_FALLBACK if outcome.is_fallback else EXIT_OK
