"""PromptRepository sobre archivos YAML.

- prompts/<id>.yaml   → un archivo por versión de prompt (el nombre del archivo es el id).
- prompts/repair/<id>.yaml → mensaje de corrección para el reintento por salida inválida.
- config/taxonomy.yaml → categorías y catálogo de acciones.

Cada YAML se valida con Pydantic al cargarse: un prompt mal escrito (clave faltante,
placeholder olvidado, ejemplo con categoría inexistente) falla al arrancar, no en producción.
"""
from __future__ import annotations

import hashlib
from functools import cached_property
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.domain.errors import ProviderConfigError
from src.domain.prompts import FewShotExample, PromptTemplate, RepairPrompt, Taxonomy


class PromptConfigError(ProviderConfigError):
    """Prompt o taxonomía inválidos / inexistentes."""


class _ExampleFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    output: dict


class _PromptFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: int
    technique: str
    description: str
    hypothesis: str
    changelog: list[str] = Field(default_factory=list)
    system: str
    user_template: str
    examples: list[_ExampleFile] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_placeholders(self) -> "_PromptFile":
        if "{{query}}" not in self.user_template:
            raise ValueError("user_template debe contener {{query}}")
        if "{{query}}" in self.system:
            raise ValueError("{{query}} no puede ir en el system prompt (la consulta es dato, no instrucción)")
        if self.examples and "{{examples}}" not in self.system:
            raise ValueError("hay examples pero el system no tiene el placeholder {{examples}}")
        if "{{examples}}" in self.system and not self.examples:
            raise ValueError("el system usa {{examples}} pero no hay examples")
        return self


class _TaxonomyFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    categories: dict[str, str]
    actions: dict[str, dict[str, str]]


class _RepairFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    version: int
    description: str
    changelog: list[str] = Field(default_factory=list)
    template: str

    @model_validator(mode="after")
    def _check_placeholder(self) -> "_RepairFile":
        if "{{error}}" not in self.template:
            raise ValueError("el template de reparación debe contener {{error}}")
        return self


class YamlPromptRepository:
    def __init__(self, prompts_dir: str | Path, taxonomy_path: str | Path,
                 repair_prompt_id: str = "json_repair_v1"):
        self._dir = Path(prompts_dir)
        self._taxonomy_path = Path(taxonomy_path)
        self._repair_path = self._dir / "repair" / f"{repair_prompt_id}.yaml"

    def list_ids(self) -> list[str]:
        return sorted(p.stem for p in self._dir.glob("*.yaml"))

    @cached_property
    def _taxonomy(self) -> Taxonomy:
        try:
            raw = _TaxonomyFile.model_validate(yaml.safe_load(self._taxonomy_path.read_text(encoding="utf-8")))
        except (OSError, ValidationError) as err:
            raise PromptConfigError(f"Taxonomía inválida en {self._taxonomy_path}: {err}") from err
        return Taxonomy(categories=raw.categories, actions=raw.actions)

    def taxonomy(self) -> Taxonomy:
        return self._taxonomy

    @cached_property
    def _repair(self) -> RepairPrompt:
        try:
            raw = _RepairFile.model_validate(yaml.safe_load(self._repair_path.read_text(encoding="utf-8")))
        except (OSError, ValidationError) as err:
            raise PromptConfigError(f"Prompt de reparación inválido en {self._repair_path}: {err}") from err
        return RepairPrompt(id=raw.id, template=raw.template)

    def repair_prompt(self) -> RepairPrompt:
        return self._repair

    def get(self, prompt_id: str) -> PromptTemplate:
        path = self._dir / f"{prompt_id}.yaml"
        if not path.is_file():
            raise PromptConfigError(
                f"No existe el prompt {prompt_id!r}. Disponibles: {', '.join(self.list_ids())}"
            )
        content = path.read_text(encoding="utf-8")
        try:
            raw = _PromptFile.model_validate(yaml.safe_load(content))
        except ValidationError as err:
            raise PromptConfigError(f"Prompt inválido en {path}: {err}") from err
        if raw.id != prompt_id:
            raise PromptConfigError(f"{path}: el campo id ({raw.id!r}) debe coincidir con el nombre del archivo")
        self._check_examples_against_taxonomy(raw, path)

        return PromptTemplate(
            id=raw.id,
            version=raw.version,
            technique=raw.technique,
            description=raw.description,
            hypothesis=raw.hypothesis,
            system_template=raw.system,
            user_template=raw.user_template,
            examples=tuple(FewShotExample(ex.query, ex.output) for ex in raw.examples),
            sha256=hashlib.sha256(content.encode("utf-8")).hexdigest()[:12],
        )

    def _check_examples_against_taxonomy(self, raw: _PromptFile, path: Path) -> None:
        """Un ejemplo con una categoría o acción inexistente le enseñaría al modelo a inventarlas."""
        taxonomy = self._taxonomy
        for i, ex in enumerate(raw.examples):
            category = ex.output.get("category")
            if category not in taxonomy.categories:
                raise PromptConfigError(f"{path}: ejemplo {i} usa la categoría desconocida {category!r}")
            unknown = set(ex.output.get("actions", [])) - taxonomy.action_codes
            if unknown:
                raise PromptConfigError(f"{path}: ejemplo {i} usa acciones fuera del catálogo: {sorted(unknown)}")
