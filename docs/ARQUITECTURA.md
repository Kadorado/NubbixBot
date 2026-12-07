# Arquitectura de NubbixBot

Diagramas de la arquitectura hexagonal liviana descrita en [ADR-001](DECISIONS.md#adr-001--arquitectura-hexagonal-liviana-puertos-y-adaptadores).
Se renderizan en GitHub y en IDEs con soporte de Mermaid.

## 1. Componentes por capas

```mermaid
flowchart TD
    subgraph ENTRY["Entrypoints (driving adapters)"]
        CLI["CLI<br/><i>src/main.py · entrypoints/cli.py</i>"]
        EVAL["Runner de evals<br/><i>evals/runner.py</i>"]
    end

    BOOT["bootstrap.py<br/><b>composition root</b><br/><i>único que conoce todos los adapters</i>"]
    CFG["config.py · Settings<br/><i>.env / variables de entorno</i>"]

    subgraph APP["Application (casos de uso)"]
        TS["TriageService<br/><i>caso de uso principal</i>"]
        IG["InputGuard<br/><i>límites · prompt injection · moderación</i>"]
        OG["OutputGuard<br/><i>leak · credenciales · promesas · URLs · moderación</i>"]
        PARSE["output_parser<br/><i>JSON + validación Pydantic</i>"]
        GW["LLMGateway<br/><i>reintentos · latencia · costo · métricas</i>"]
        RETRY["RetryPolicy<br/><i>backoff</i>"]
    end

    subgraph DOM["Domain (sin SDKs)"]
        CONTRACT["Contrato TriageResponse<br/><i>domain/contract.py</i>"]
        MODELS["LLMRequest · LLMResponse<br/><i>domain/models.py · prompts.py · pricing.py</i>"]
        PORTS["Puertos (typing.Protocol)<br/><i>LLMProvider · Moderator · MetricsSink · PromptRepository</i>"]
    end

    subgraph ADP["Adapters (driven)"]
        MOCK["MockProvider"]
        OAI["OpenAIProvider"]
        ANT["AnthropicProvider"]
        MODO["OpenAIModerator"]
        MODL["LocalModerator<br/><i>heurística</i>"]
        PROMPTS["YamlPromptRepository<br/><i>valida esquema al cargar</i>"]
        PRICE["YamlPricingTable"]
        SINK["JsonlMetricsSink<br/><i>append-only</i>"]
    end

    subgraph EXT["Sistemas externos y archivos"]
        OPENAI_API[("OpenAI API")]
        ANTH_API[("Anthropic API")]
        PROMPT_FILES[("prompts/*.yaml<br/>prompts/repair/")]
        TAX_FILE[("config/taxonomy.yaml")]
        PRICING_FILE[("config/pricing.yaml")]
        METRICS_FILE[("data/metrics.jsonl")]
    end

    %% Entrada
    CLI --> BOOT
    EVAL --> BOOT
    CFG -. "settings" .-> BOOT
    BOOT -. "construye e inyecta" .-> TS
    BOOT -. "construye e inyecta" .-> GW

    %% Aplicación
    TS --> IG
    TS --> PARSE
    TS --> OG
    TS --> GW
    GW --> RETRY

    %% Puertos (la aplicación depende de puertos, no de adapters)
    TS -- "usa puerto" --> PORTS
    GW -- "usa puerto" --> PORTS
    IG -- "usa puerto" --> PORTS
    OG -- "usa puerto" --> PORTS

    %% Adapters implementan puertos
    MOCK -. implementa .-> PORTS
    OAI -. implementa .-> PORTS
    ANT -. implementa .-> PORTS
    MODO -. implementa .-> PORTS
    MODL -. implementa .-> PORTS
    PROMPTS -. implementa .-> PORTS
    SINK -. implementa .-> PORTS

    CONTRACT --- MODELS

    %% Adapters hacia afuera
    OAI --> OPENAI_API
    MODO --> OPENAI_API
    ANT --> ANTH_API
    PROMPTS --> PROMPT_FILES
    PROMPTS --> TAX_FILE
    PRICE --> PRICING_FILE
    SINK --> METRICS_FILE

    classDef entry fill:#e3f2fd,stroke:#1565c0,color:#0d47a1
    classDef app fill:#e8f5e9,stroke:#2e7d32,color:#1b5e20
    classDef dom fill:#fff8e1,stroke:#f9a825,color:#6d4c00
    classDef adp fill:#f3e5f5,stroke:#6a1b9a,color:#4a148c
    classDef ext fill:#eeeeee,stroke:#616161,color:#212121
    class CLI,EVAL entry
    class TS,IG,OG,PARSE,GW,RETRY app
    class CONTRACT,MODELS,PORTS dom
    class MOCK,OAI,ANT,MODO,MODL,PROMPTS,PRICE,SINK adp
    class OPENAI_API,ANTH_API,PROMPT_FILES,TAX_FILE,PRICING_FILE,METRICS_FILE ext
```

**Regla de dependencia:** `entrypoints` → `bootstrap` → `application` → `domain`. Los adapters dependen del dominio (implementan puertos); la aplicación nunca importa un SDK ni un adapter concreto.

## 2. Flujo de una consulta

```mermaid
flowchart LR
    Q(["Consulta del cliente"]) --> IN{"Guardrail de entrada<br/>(L1 límites · L2 injection · L3 moderación)"}
    IN -- "bloquea" --> B1[/"status blocked_input<br/>exit 4 · 0 tokens"/]
    IN -- "ok (saneada)" --> RENDER["Renderiza prompt versionado<br/>+ taxonomía"]
    RENDER --> LLM["LLMGateway → LLMProvider<br/>(reintentos transitorios)"]
    LLM -- "error del proveedor" --> FB1[/"fallback_provider_error<br/>exit 3"/]
    LLM --> VAL{"¿JSON válido<br/>contra contrato?"}
    VAL -- "no, quedan intentos" --> REP["Reparación: se reenvía<br/>la última respuesta + el error"]
    REP --> LLM
    VAL -- "no, agotados" --> FB2[/"fallback_invalid_output<br/>exit 3"/]
    VAL -- "sí" --> OUT{"Guardrail de salida<br/>(leak · credenciales · promesas · URLs · moderación)"}
    OUT -- "viola" --> B2[/"blocked_output → fallback<br/>exit 4"/]
    OUT -- "ok" --> OK[/"ok / ok_after_repair<br/>exit 0"/]

    OK --> M[("data/metrics.jsonl<br/>llm_call + triage_request")]
    B1 --> M
    B2 --> M
    FB1 --> M
    FB2 --> M
```

**Garantía:** `triage()` siempre devuelve un `TriageResponse` válido. Solo se propaga `ProviderConfigError` (error de operador: falta API key o prompt inexistente), y falla al arrancar.

## 3. Códigos de salida de la CLI

| Código | Status interno | Significado |
|---|---|---|
| `0` | `ok` / `ok_after_repair` | Respuesta del modelo validada |
| `3` | `fallback_*` | Escalar a humano (JSON inválido tras reintentos o proveedor caído) |
| `4` | `blocked_input` / `blocked_output` | Bloqueado por guardrail |
| `2` | — | Error de configuración (no hay respuesta) |
