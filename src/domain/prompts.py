"""Modelo de dominio de los prompts versionados y su renderizado.

Los textos viven en prompts/*.yaml y config/taxonomy.yaml (fuera del código); acá solo
está la lógica pura para combinarlos. Placeholders soportados:

  {{categories}}  → categorías con su definición (de la taxonomía)
  {{actions}}     → catálogo de acciones permitidas (de la taxonomía)
  {{examples}}    → ejemplos few-shot del propio YAML
  {{query}}       → consulta del cliente (solo en user_template)

Se usan llaves dobles con reemplazo literal (no str.format) porque los prompts contienen
JSON con llaves simples que str.format interpretaría como campos.
"""
from __future__ import annotations

import json
from dataclasses import dataclass


@dataclass(frozen=True)
class Taxonomy:
    categories: dict[str, str]            # nombre → definición
    actions: dict[str, dict[str, str]]    # grupo → {código → descripción}

    @property
    def category_names(self) -> tuple[str, ...]:
        return tuple(self.categories)

    @property
    def action_codes(self) -> frozenset[str]:
        return frozenset(code for group in self.actions.values() for code in group)

    def categories_text(self) -> str:
        return "\n".join(f"- {name}: {desc}" for name, desc in self.categories.items())

    def actions_text(self) -> str:
        lines = []
        for group, actions in self.actions.items():
            lines.append(f"[{group}]")
            lines.extend(f"- {code}: {desc}" for code, desc in actions.items())
        return "\n".join(lines)


@dataclass(frozen=True)
class FewShotExample:
    query: str
    output: dict


@dataclass(frozen=True)
class RenderedPrompt:
    system: str
    user: str


@dataclass(frozen=True)
class PromptTemplate:
    id: str
    version: int
    technique: str
    description: str
    hypothesis: str
    system_template: str
    user_template: str
    examples: tuple[FewShotExample, ...]
    sha256: str  # hash del archivo YAML: detecta ediciones sin cambio de versión

    def render(self, query: str, taxonomy: Taxonomy) -> RenderedPrompt:
        shared = {
            "{{categories}}": taxonomy.categories_text(),
            "{{actions}}": taxonomy.actions_text(),
            "{{examples}}": self._examples_text(),
        }
        system = _replace_all(self.system_template, shared).strip()
        # La consulta se inserta AL FINAL y solo en el user_template: si el usuario escribe
        # "{{actions}}" en su consulta, no se expande.
        user = _replace_all(self.user_template, shared).replace("{{query}}", query.strip()).strip()
        return RenderedPrompt(system=system, user=user)

    def _examples_text(self) -> str:
        blocks = [
            f"Consulta: {ex.query}\nRespuesta: {json.dumps(ex.output, ensure_ascii=False)}"
            for ex in self.examples
        ]
        return "\n\n".join(blocks)


@dataclass(frozen=True)
class RepairPrompt:
    """Mensaje de corrección para el reintento por salida inválida (prompts/repair/*.yaml)."""

    id: str
    template: str  # contiene {{error}}

    def render(self, error: str) -> str:
        return self.template.replace("{{error}}", error).strip()


def _replace_all(text: str, replacements: dict[str, str]) -> str:
    for placeholder, value in replacements.items():
        text = text.replace(placeholder, value)
    return text
