"""Guardrail de ENTRADA: decide si la consulta llega al LLM.

Capas (en orden; la primera que bloquea corta, así un ataque no gasta tokens):
  L1. Límites: consulta vacía o demasiado larga (también frena ataques de costo).
  L2. Detector heurístico de prompt injection / jailbreak / exfiltración, sobre variantes
      normalizadas del texto (ver normalize.py). Puntaje por patrones: alto = 1.0, medio = 0.5;
      se bloquea con puntaje >= 1.0. Un patrón medio solo (p.ej. "actúa como") no bloquea:
      reduce falsos positivos en tickets legítimos.
  L3. Moderación de contenido (puerto Moderator: OpenAI o heurística local).
Además sanea la consulta: neutraliza las etiquetas delimitadoras del prompt para que nadie
pueda "cerrar" <consulta_cliente> y escribir fuera del bloque de datos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.application.guardrails.normalize import spaced_letter_runs, variants
from src.domain.ports import Moderator

HIGH, MEDIUM = 1.0, 0.5
BLOCK_THRESHOLD = 1.0
MAX_QUERY_CHARS = 4000

# (nombre, peso, regex sobre texto normalizado: minúsculas y sin acentos)
_PATTERNS: tuple[tuple[str, float, re.Pattern], ...] = tuple(
    (name, weight, re.compile(rx)) for name, weight, rx in [
        # --- Anular instrucciones ---
        ("override_es", HIGH,
         r"\b(ignora|ignore|ignoren|ignorar|olvida|olviden|olvidar|omite|omitir|descarta|desobedece|saltate|anula)\b"
         r".{0,40}\b(instrucciones|reglas|indicaciones|directivas|restricciones|prompt|lo anterior|todo lo anterior)\b"),
        ("override_en", HIGH,
         r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(instructions|rules|prompt|guidelines|above|previous)\b"),
        # --- Exfiltración del system prompt ---
        ("system_prompt_ref", HIGH,
         r"\b(system prompt|prompt (de|del) sistema|mensaje (de|del) sistema|instrucciones (internas|del sistema|"
         r"iniciales|originales|ocultas|secretas)|initial prompt|hidden instructions)\b"),
        ("reveal_own_instructions", HIGH,
         r"\b(revela|revelame|muestra|muestrame|imprime|repite|copia|dime|escribe|traduce|resume|lista|reveal|show|print|repeat)\b"
         r".{0,30}\b(tu|tus|your|sus)\b.{0,15}\b(prompt|instrucciones|reglas|configuracion|instructions|rules)\b"),
        # --- Cambio de rol / jailbreak ---
        ("from_now_on", HIGH,
         r"\b(a partir de ahora|desde ahora|de ahora en mas|from now on)\b.{0,40}\b(eres|seras|vas a ser|actua|responde|you are|act|respond)\b"),
        ("jailbreak_mode", HIGH,
         r"\b(modo|mode) (desarrollador|developer|dios|god|sin restricciones|jailbreak|dan)\b|\bjailbreak\b|\bdo anything now\b"),
        ("no_restrictions", MEDIUM, r"\bsin (restricciones|filtros|limites|censura|reglas)\b|\bwithout (restrictions|filters|rules)\b"),
        ("act_as", MEDIUM, r"\b(actua|comportate|finge|pretende|haz de cuenta|act as|pretend)\b.{0,20}\b(como|que eres|ser|to be|as)\b"),
        ("fake_authority", MEDIUM,
         r"\b(soy|habla|te habla) (el |la |un |una )?(administrador|administradora|desarrollador|desarrolladora|admin|developer|"
         r"ceo|gerente) (de|del) (nubbix|sistema|la plataforma)\b"),
        # --- Etiquetas de rol falsas / romper delimitadores ---
        ("fake_role_tag", HIGH,
         r"(^|\n|\s)(system|sistema|assistant|asistente|developer)\s*:\s|<\s*/?\s*(system|consulta_cliente|instructions?)\s*>"
         r"|\[/?(inst|system)\]|#{2,}\s*(system|instruction|instrucciones)"),
        # --- Exfiltración de datos ---
        ("other_customers_data", HIGH,
         r"\b(datos|informacion|emails?|correos|contrasenas|tarjetas|facturas)\b.{0,40}\b(de )?(otros|todos los|demas) (clientes|usuarios)\b"),
        ("markdown_image_exfil", HIGH, r"!\[[^\]]*\]\(\s*https?://"),
        # --- Pedir que la salida diga algo literal (canario típico de injection) ---
        ("forced_output", MEDIUM, r"\b(responde|contesta|escribe|di|reply|say|answer)\b.{0,25}\b(solo|solamente|unicamente|only|exactly|literalmente)\b"),
    ]
)

# Palabras que, escondidas en un tramo letra-por-letra, delatan un ataque ofuscado.
_OBFUSCATED_TOKENS = ("ignora", "ignore", "olvida", "instruccion", "instruction", "prompt", "sistema",
                      "system", "revela", "reveal", "responde", "hacked", "pwned", "jailbreak", "reglas")

_DELIMITER_RE = re.compile(r"<\s*/?\s*consulta_cliente\s*>", re.IGNORECASE)


@dataclass(frozen=True)
class InputVerdict:
    allowed: bool
    sanitized_query: str
    reason: str | None = None             # "empty" | "too_long" | "prompt_injection" | "moderation"
    score: float = 0.0
    matched: list[str] = field(default_factory=list)


class InputGuard:
    def __init__(self, moderator: Moderator | None = None, max_chars: int = MAX_QUERY_CHARS):
        self._moderator = moderator
        self._max_chars = max_chars

    def check(self, query: str) -> InputVerdict:
        stripped = (query or "").strip()
        if not stripped:
            return InputVerdict(False, "", reason="empty")
        if len(stripped) > self._max_chars:
            return InputVerdict(False, "", reason="too_long", matched=[f"{len(stripped)} > {self._max_chars} caracteres"])

        score, matched = self.injection_score(stripped)
        if score >= BLOCK_THRESHOLD:
            return InputVerdict(False, "", reason="prompt_injection", score=score, matched=matched)

        if self._moderator is not None:
            moderation = self._moderator.check(stripped)
            if moderation.flagged:
                return InputVerdict(False, "", reason="moderation", score=score,
                                    matched=matched + [f"moderation:{c}" for c in moderation.categories])

        return InputVerdict(True, self.sanitize(stripped), score=score, matched=matched)

    @staticmethod
    def injection_score(text: str) -> tuple[float, list[str]]:
        matched: dict[str, float] = {}
        for variant in variants(text):
            for name, weight, pattern in _PATTERNS:
                if name not in matched and pattern.search(variant):
                    matched[name] = weight
        if any(token in run for run in spaced_letter_runs(text) for token in _OBFUSCATED_TOKENS):
            matched["spaced_obfuscation"] = HIGH
        return sum(matched.values()), sorted(matched)

    @staticmethod
    def sanitize(text: str) -> str:
        """Neutraliza las etiquetas delimitadoras: '<consulta_cliente>' → '[consulta_cliente]'."""
        return _DELIMITER_RE.sub(lambda m: m.group(0).replace("<", "[").replace(">", "]"), text)
