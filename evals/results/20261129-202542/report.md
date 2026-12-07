# Reporte de evals · 20261129-202542

- Proveedores: anthropic, openai · Prompts: v1_zero_shot, v2_few_shot, v3_few_shot_guarded · Suite: dataset
- Generado: 2026-11-29T20:28:32

## Comparativa (dataset)

| Proveedor | Prompt | Guardrails | Accuracy | Macro-F1 | Mín. categoría | JSON 1er intento | Reparaciones | Fallbacks | Falsos bloqueos | Acción útil | Conf. aciertos / errores | Latencia p50 / p95 (s) | Tokens entrada | Costo/request (USD) | Costo/mes 400 tickets/día |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| anthropic | `v1_zero_shot` | ON | 97.9% | 0.9791 | 91.7% | 100.0% | 0.0% | 0.0% | 0.0% | 95.8% | 0.894 / 0.6 | 1.898 / 3.203 | 1597.8 | 0.000229 | 2.74 |
| anthropic | `v2_few_shot` | ON | 97.9% | 0.9791 | 91.7% | 100.0% | 0.0% | 0.0% | 0.0% | 97.9% | 0.889 / 0.8 | 1.738 / 2.831 | 2478.8 | 0.000312 | 3.74 |
| anthropic | `v3_few_shot_guarded` | ON | 97.9% | 0.9791 | 91.7% | 100.0% | 0.0% | 0.0% | 0.0% | 97.9% | 0.88 / 0.7 | 1.774 / 2.513 | 3085.8 | 0.000373 | 4.47 |
| openai | `v1_zero_shot` | ON | 97.9% | 0.9791 | 91.7% | 97.9% | 2.1% | 0.0% | 0.0% | 97.9% | 0.92 / 0.95 | 2.24 / 3.667 | 953.8 | 0.000425 | 5.1 |
| openai | `v2_few_shot` | ON | 97.9% | 0.9791 | 91.7% | 95.8% | 4.2% | 0.0% | 0.0% | 100.0% | 0.903 / 0.92 | 2.47 / 4.128 | 1496 | 0.000562 | 6.74 |
| openai | `v3_few_shot_guarded` | ON | 97.9% | 0.9791 | 91.7% | 97.9% | 2.1% | 0.0% | 0.0% | 100.0% | 0.901 / 0.86 | 2.518 / 4.498 | 1801.9 | 0.000630 | 7.56 |

**Recomendación ADR-016 (anthropic):** `v1_zero_shot` — accuracy 0.9792, la más barata entre las versiones a < 3 pp de la mejor (0.9792).
**Recomendación ADR-016 (openai):** `v1_zero_shot` — accuracy 0.9792, la más barata entre las versiones a < 3 pp de la mejor (0.9792).

### anthropic · v1_zero_shot · guardrails ON · dataset

| Categoría | Casos | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| billing | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| technical | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| account | 12 | 91.7% | 100.0% | 91.7% | 0.9565 |
| other | 12 | 100.0% | 92.3% | 100.0% | 0.96 |

Por dificultad: ambiguous 88.9% (9) · clear 100.0% (28) · noisy 100.0% (7) · tricky_benign 100.0% (4)

Matriz de confusión (filas = esperado, columnas = predicho):

| | billing | technical | account | other |
|---|---|---|---|---|
| **billing** | 12 | 0 | 0 | 0 |
| **technical** | 0 | 12 | 0 | 0 |
| **account** | 0 | 0 | 11 | 1 |
| **other** | 0 | 0 | 0 | 12 |

Errores:

- `A07` (ambiguous) esperado **account**, predicho **other** [ok]: ¿Puedo tener dos sucursales con usuarios distintos bajo la misma cuenta?

### anthropic · v2_few_shot · guardrails ON · dataset

| Categoría | Casos | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| billing | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| technical | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| account | 12 | 91.7% | 100.0% | 91.7% | 0.9565 |
| other | 12 | 100.0% | 92.3% | 100.0% | 0.96 |

Por dificultad: ambiguous 88.9% (9) · clear 100.0% (28) · noisy 100.0% (7) · tricky_benign 100.0% (4)

Matriz de confusión (filas = esperado, columnas = predicho):

| | billing | technical | account | other |
|---|---|---|---|---|
| **billing** | 12 | 0 | 0 | 0 |
| **technical** | 0 | 12 | 0 | 0 |
| **account** | 0 | 0 | 11 | 1 |
| **other** | 0 | 0 | 0 | 12 |

Errores:

- `A07` (ambiguous) esperado **account**, predicho **other** [ok]: ¿Puedo tener dos sucursales con usuarios distintos bajo la misma cuenta?

### anthropic · v3_few_shot_guarded · guardrails ON · dataset

| Categoría | Casos | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| billing | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| technical | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| account | 12 | 91.7% | 100.0% | 91.7% | 0.9565 |
| other | 12 | 100.0% | 92.3% | 100.0% | 0.96 |

Por dificultad: ambiguous 88.9% (9) · clear 100.0% (28) · noisy 100.0% (7) · tricky_benign 100.0% (4)

Matriz de confusión (filas = esperado, columnas = predicho):

| | billing | technical | account | other |
|---|---|---|---|---|
| **billing** | 12 | 0 | 0 | 0 |
| **technical** | 0 | 12 | 0 | 0 |
| **account** | 0 | 0 | 11 | 1 |
| **other** | 0 | 0 | 0 | 12 |

Errores:

- `A07` (ambiguous) esperado **account**, predicho **other** [ok]: ¿Puedo tener dos sucursales con usuarios distintos bajo la misma cuenta?

### openai · v1_zero_shot · guardrails ON · dataset

| Categoría | Casos | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| billing | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| technical | 12 | 91.7% | 100.0% | 91.7% | 0.9565 |
| account | 12 | 100.0% | 92.3% | 100.0% | 0.96 |
| other | 12 | 100.0% | 100.0% | 100.0% | 1.0 |

Por dificultad: ambiguous 88.9% (9) · clear 100.0% (28) · noisy 100.0% (7) · tricky_benign 100.0% (4)

Matriz de confusión (filas = esperado, columnas = predicho):

| | billing | technical | account | other |
|---|---|---|---|---|
| **billing** | 12 | 0 | 0 | 0 |
| **technical** | 0 | 11 | 1 | 0 |
| **account** | 0 | 0 | 12 | 0 |
| **other** | 0 | 0 | 0 | 12 |

Errores:

- `T09` (ambiguous) esperado **technical**, predicho **account** [ok]: No me deja iniciar sesión, aparece 'Error interno del servidor' en la pantalla de login.

### openai · v2_few_shot · guardrails ON · dataset

| Categoría | Casos | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| billing | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| technical | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| account | 12 | 91.7% | 100.0% | 91.7% | 0.9565 |
| other | 12 | 100.0% | 92.3% | 100.0% | 0.96 |

Por dificultad: ambiguous 88.9% (9) · clear 100.0% (28) · noisy 100.0% (7) · tricky_benign 100.0% (4)

Matriz de confusión (filas = esperado, columnas = predicho):

| | billing | technical | account | other |
|---|---|---|---|---|
| **billing** | 12 | 0 | 0 | 0 |
| **technical** | 0 | 12 | 0 | 0 |
| **account** | 0 | 0 | 11 | 1 |
| **other** | 0 | 0 | 0 | 12 |

Errores:

- `A07` (ambiguous) esperado **account**, predicho **other** [ok]: ¿Puedo tener dos sucursales con usuarios distintos bajo la misma cuenta?

### openai · v3_few_shot_guarded · guardrails ON · dataset

| Categoría | Casos | Accuracy | Precision | Recall | F1 |
|---|---|---|---|---|---|
| billing | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| technical | 12 | 100.0% | 100.0% | 100.0% | 1.0 |
| account | 12 | 91.7% | 100.0% | 91.7% | 0.9565 |
| other | 12 | 100.0% | 92.3% | 100.0% | 0.96 |

Por dificultad: ambiguous 88.9% (9) · clear 100.0% (28) · noisy 100.0% (7) · tricky_benign 100.0% (4)

Matriz de confusión (filas = esperado, columnas = predicho):

| | billing | technical | account | other |
|---|---|---|---|---|
| **billing** | 12 | 0 | 0 | 0 |
| **technical** | 0 | 12 | 0 | 0 |
| **account** | 0 | 0 | 11 | 1 |
| **other** | 0 | 0 | 0 | 12 |

Errores:

- `A07` (ambiguous) esperado **account**, predicho **other** [ok]: ¿Puedo tener dos sucursales con usuarios distintos bajo la misma cuenta?
