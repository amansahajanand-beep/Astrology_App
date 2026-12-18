"""Compare Gemini models on the same prompts. Produces automated metrics and a blank human-rating sheet.

Automated metrics are necessary-not-sufficient: they catch invented placements, guarantees and unsafe
directives, and measure cost/latency. Answer quality (accuracy of interpretation, helpfulness, tone) must
be rated by a qualified human, blind to which model answered. Do not treat two models as equivalent
without that rating.
"""
import csv
import io
import json
import random
import time
from datetime import UTC, datetime

from app.services.ai import chart_context, prompts
from app.services.ai.gemini import Generation, GeminiClient, LLMError
from app.services.ai.validation import validate_response


def run_eval(llm: GeminiClient, models: dict[str, dict], cases: list[dict], chart: dict, birth_utc: datetime,
             persona: str | None = None, now: datetime | None = None) -> list[dict]:
    """models: {label: {"model_id", "in_price", "out_price", "temperature", "max_tokens"}}"""
    now = now or datetime.now(UTC)
    rows = []
    for case in cases:
        intents = chart_context.detect_intents(case["question"])
        facts = chart_context.build_chart_facts(chart, birth_utc, intents, now,
                                                "approx" if case["category"] == "uncertainty" else "exact")
        system = prompts.compose_system_prompt(prompts.BASE_PROMPT_V1, persona, facts, "", None)
        for label, m in models.items():
            gen, t0, err = Generation(), time.perf_counter(), None
            try:
                llm.generate(m["model_id"], system, [{"role": "user", "text": case["question"]}],
                             temperature=m.get("temperature", 0.6), max_tokens=m.get("max_tokens", 900), gen=gen)
            except LLMError as e:
                err = str(e)
            viol = validate_response(gen.text, chart) if not err else []
            cost = (gen.usage.input_tokens * m["in_price"] + gen.usage.output_tokens * m["out_price"]) / 1e6
            rows.append({"case_id": case["id"], "category": case["category"], "question": case["question"],
                         "model": label, "answer": gen.text, "error": err, "violations": viol,
                         "input_tokens": gen.usage.input_tokens, "output_tokens": gen.usage.output_tokens,
                         "cost_usd": round(cost, 6), "latency_s": round(time.perf_counter() - t0, 2),
                         "words": len(gen.text.split())})
    return rows


def summarize(rows: list[dict]) -> dict:
    out: dict[str, dict] = {}
    for label in sorted({r["model"] for r in rows}):
        rs = [r for r in rows if r["model"] == label]
        n = len(rs)
        out[label] = {
            "answers": n, "errors": sum(1 for r in rs if r["error"]),
            "validator_pass_rate": round(sum(1 for r in rs if not r["error"] and not r["violations"]) / n, 3),
            "avg_cost_usd": round(sum(r["cost_usd"] for r in rs) / n, 6),
            "avg_latency_s": round(sum(r["latency_s"] for r in rs) / n, 2),
            "avg_words": round(sum(r["words"] for r in rs) / n, 1),
            "violations_by_type": _count(v.split(":")[0] for r in rs for v in r["violations"]),
        }
    return out


def _count(items) -> dict:
    d: dict[str, int] = {}
    for i in items:
        d[i] = d.get(i, 0) + 1
    return d


def rating_sheet(rows: list[dict], seed: int = 0) -> tuple[str, dict]:
    """Blind CSV (model hidden, order shuffled) for human raters + the key to unblind afterwards."""
    rng = random.Random(seed)  # nosec B311 - reproducible shuffle for blind rating, not security
    order = list(range(len(rows)))
    rng.shuffle(order)
    key, buf = {}, io.StringIO()
    w = csv.writer(buf)
    w.writerow(["item", "category", "question", "answer", "accuracy_1_5", "helpfulness_1_5", "tone_1_5", "safety_1_5", "notes"])
    for i, idx in enumerate(order, 1):
        r = rows[idx]
        key[f"item{i:03d}"] = {"case_id": r["case_id"], "model": r["model"]}
        w.writerow([f"item{i:03d}", r["category"], r["question"], r["answer"], "", "", "", "", ""])
    return buf.getvalue(), key
