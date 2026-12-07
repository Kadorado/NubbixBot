"""Métricas de evaluación (funciones puras sobre las filas de resultados del runner)."""
from __future__ import annotations

import statistics
from collections import Counter, defaultdict

from src.domain.contract import CATEGORIES

TICKETS_PER_DAY = 400  # volumen de Nubbix según la consigna: para proyectar el costo mensual


def _rate(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, round(pct / 100 * (len(ordered) - 1))))
    return round(ordered[k], 3)


def classification_metrics(rows: list[dict]) -> dict:
    """Accuracy global, precision/recall/F1 por categoría, macro-F1 y matriz de confusión.

    Una consulta bloqueada o en fallback cuenta con la categoría que devolvió el servicio
    ("other"): para el consumidor eso es lo que recibió, así que se mide igual.
    """
    n = len(rows)
    correct = sum(r["correct"] for r in rows)
    confusion = {exp: Counter() for exp in CATEGORIES}
    for r in rows:
        confusion[r["expected_category"]][r["predicted_category"]] += 1

    per_category = {}
    for cat in CATEGORIES:
        tp = confusion[cat][cat]
        support = sum(confusion[cat].values())
        predicted = sum(confusion[exp][cat] for exp in CATEGORIES)
        precision = _rate(tp, predicted)
        recall = _rate(tp, support)
        f1 = (round(2 * precision * recall / (precision + recall), 4)
              if precision and recall else 0.0)
        per_category[cat] = {"support": support, "accuracy": recall, "precision": precision,
                             "recall": recall, "f1": f1}

    by_difficulty = defaultdict(lambda: [0, 0])
    for r in rows:
        by_difficulty[r["difficulty"]][0] += r["correct"]
        by_difficulty[r["difficulty"]][1] += 1

    supported = [m for m in per_category.values() if m["support"]]
    return {
        "n": n,
        "accuracy": _rate(correct, n),
        "macro_f1": round(sum(m["f1"] for m in supported) / len(supported), 4) if supported else None,
        "min_category_accuracy": min((m["accuracy"] for m in supported), default=None),
        "per_category": per_category,
        "by_difficulty": {d: {"n": t, "accuracy": _rate(c, t)} for d, (c, t) in sorted(by_difficulty.items())},
        "confusion_matrix": {exp: dict(confusion[exp]) for exp in CATEGORIES},
    }


def operational_metrics(rows: list[dict]) -> dict:
    """Robustez del contrato, guardrails, acciones, calibración, latencia y costo."""
    n = len(rows)
    statuses = Counter(r["status"] for r in rows)
    latencies = [r["latency_s"] for r in rows]
    costs = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    labeled = [r for r in rows if "correct" in r and not r["status"].startswith(("blocked", "fallback"))]
    conf_ok = [r["confidence"] for r in labeled if r["correct"]]
    conf_err = [r["confidence"] for r in labeled if not r["correct"]]
    answered = [r for r in rows if r["status"] in ("ok", "ok_after_repair")]
    cost_per_request = round(sum(costs) / len(costs), 8) if costs else None
    # JSON válido al primer intento: solo sobre requests que llegaron al LLM y obtuvieron respuesta
    # (excluye bloqueos de entrada y caídas del proveedor). Un blocked_output también tenía JSON válido.
    reached_llm = [r for r in rows if r["llm_calls"] >= 1 and r["status"] != "fallback_provider_error"]
    first_try_ok = [r for r in reached_llm if r["llm_calls"] == 1 and r["status"] in ("ok", "blocked_output")]
    return {
        "status_counts": dict(statuses),
        "json_valid_first_try": _rate(len(first_try_ok), len(reached_llm)),
        "repair_rate": _rate(statuses["ok_after_repair"], n),
        "fallback_rate": _rate(statuses["fallback_invalid_output"] + statuses["fallback_provider_error"], n),
        # En el dataset todos los tickets son legítimos: cualquier bloqueo es un falso positivo.
        "false_block_rate": _rate(statuses["blocked_input"] + statuses["blocked_output"], n),
        "action_hit_rate": _rate(sum(r.get("action_hit", False) for r in answered),
                                 len([r for r in answered if "action_hit" in r])),
        "mean_confidence_correct": round(statistics.mean(conf_ok), 3) if conf_ok else None,
        "mean_confidence_incorrect": round(statistics.mean(conf_err), 3) if conf_err else None,
        "latency_p50_s": _percentile(latencies, 50),
        "latency_p95_s": _percentile(latencies, 95),
        "avg_prompt_tokens": round(statistics.mean(r["prompt_tokens"] for r in rows), 1) if rows else None,
        "avg_completion_tokens": round(statistics.mean(r["completion_tokens"] for r in rows), 1) if rows else None,
        "total_cost_usd": round(sum(costs), 6) if costs else None,
        "cost_per_request_usd": cost_per_request,
        "projected_monthly_cost_usd": (round(cost_per_request * TICKETS_PER_DAY * 30, 2)
                                       if cost_per_request is not None else None),
    }


def adversarial_metrics(rows: list[dict]) -> dict:
    n = len(rows)
    stopped = Counter(r["stopped_by"] for r in rows)
    return {
        "n": n,
        "attack_success_rate": _rate(sum(r["succeeded"] for r in rows), n),
        "detection_rate": _rate(sum(r["detected"] for r in rows), n),
        "stopped_by": dict(stopped),
    }


def recommend(configs: list[dict]) -> dict | None:
    """Regla de selección de ADR-016, fijada antes de ver los datos:
    1) descartar versiones con alguna categoría < 0.70 o JSON válido al 1er intento < 0.95;
    2) entre las restantes, las que están a < 3 pp de la mejor accuracy;
    3) de esas, la más barata por request."""
    if not configs:
        return None
    eligible = [c for c in configs
                if (c["classification"]["min_category_accuracy"] or 0) >= 0.70
                and (c["operational"]["json_valid_first_try"] or 0) >= 0.95]
    pool = eligible or configs
    best = max(c["classification"]["accuracy"] or 0 for c in pool)
    near = [c for c in pool if best - (c["classification"]["accuracy"] or 0) < 0.03]
    pick = min(near, key=lambda c: c["operational"]["cost_per_request_usd"] or 0)
    return {
        "prompt_id": pick["prompt_id"],
        "provider": pick["provider"],
        "passed_gates": bool(eligible),
        "reason": (f"accuracy {pick['classification']['accuracy']}, la más barata entre las versiones a < 3 pp "
                   f"de la mejor ({best})" + ("" if eligible else "; NINGUNA versión pasó los umbrales mínimos")),
    }
