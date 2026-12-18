"""Admin CLI.  Usage (from backend/):
  python scripts_cli.py make-admin user@example.com
  python scripts_cli.py seed-sources
  python scripts_cli.py seed-personas
  python scripts_cli.py reconcile        (daily + after incidents: settles missed payments, checks the ledger)
  python scripts_cli.py sweep            (run every ~30s from cron/systemd: ends idle/exhausted consultations)
  python scripts_cli.py eval-models      (needs GEMINI_API_KEY; compares the default and escalation routes)
"""
import sys

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import User
from app.services.knowledge.seed import seed_sources


def eval_models(db) -> int:
    import json, pathlib
    from datetime import UTC, datetime
    from app.services.ai import routing
    from app.services.ai.factory import get_llm
    from app.services.ai.model_eval import rating_sheet, run_eval, summarize
    from app.services.astrology.engine import compute_chart
    routing.seed_routes(db)
    models = {}
    for tier in ("default", "escalation"):
        r = routing.get_route(db, tier)
        if r:
            models[f"{tier}:{r.model_id}"] = {"model_id": r.model_id, "in_price": float(r.input_price_per_million),
                "out_price": float(r.output_price_per_million), "temperature": float(r.temperature), "max_tokens": r.max_output_tokens}
    birth = datetime(1990, 5, 15, 5, 0, tzinfo=UTC)  # fixture chart (Pune), same as the dasha reference tests
    chart = compute_chart(birth, 18.5204, 73.8567)
    cases = json.load(open("eval/vedic_questions.json"))["cases"]
    rows = run_eval(get_llm(), models, cases, chart, birth)
    out = pathlib.Path("eval/results"); out.mkdir(exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    sheet, key = rating_sheet(rows)
    (out / f"{stamp}-raw.json").write_text(json.dumps(rows, indent=1))
    (out / f"{stamp}-rating-sheet.csv").write_text(sheet, encoding="utf-8")
    (out / f"{stamp}-rating-key.json").write_text(json.dumps(key, indent=1))
    print(json.dumps(summarize(rows), indent=1))
    print(f"Wrote results to eval/results/{stamp}-*  (have a qualified human rate the CSV blind)")
    return 0


def sweep_loop(every: int = 15) -> int:
    """Long-running billing sweeper (run under systemd with Restart=always). A fresh DB session each pass,
    so one failure never wedges the loop; /api/v1/health/billing turns unhealthy if this stops."""
    import logging, time
    from app.core.middleware import configure_logging
    from app.services.consultation.billing import sweep
    configure_logging()
    log = logging.getLogger("sweeper")
    while True:
        try:
            with SessionLocal() as db:
                res = sweep(db)
            if res["checked"]:
                log.info("sweep %s", res)
        except Exception:  # noqa: BLE001
            log.exception("sweep failed; retrying")
        time.sleep(every)


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "sweep-loop":
        return sweep_loop(int(sys.argv[2]) if len(sys.argv) > 2 else 15)
    with SessionLocal() as db:
        if cmd == "make-admin" and len(sys.argv) == 3:
            u = db.scalar(select(User).where(User.email == sys.argv[2].lower()))
            if not u:
                print("No such user"); return 1
            u.role = "admin"; db.commit(); print(f"{u.email} is now admin"); return 0
        if cmd == "enable-rls":
            # Run after any migration that adds tables (Supabase exposes `public` over REST: no RLS = open to the anon key).
            from sqlalchemy import text
            if db.bind.dialect.name != "postgresql":
                print("Not PostgreSQL: nothing to do"); return 0
            db.execute(text("""DO $$ DECLARE r record; BEGIN
              FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
                EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.tablename);
              END LOOP; END $$;"""))
            db.commit()
            off = db.execute(text("select tablename from pg_tables where schemaname='public' and not rowsecurity")).all()
            print("tables WITHOUT row level security:", [r[0] for r in off] or "none"); return 1 if off else 0
        if cmd == "seed-sources":
            print(f"Added {seed_sources(db)} source(s) (all unverified)"); return 0
        if cmd == "reconcile":
            import json
            from app.services.payments.gateway import get_gateway
            from app.services.payments.service import reconcile
            rep = reconcile(db, get_gateway()); print(json.dumps(rep, indent=1))
            return 1 if rep["ledger_mismatches"] or rep["amount_mismatch"] or rep["refunds_unresolved"] else 0
        if cmd == "sweep":
            from app.services.consultation.billing import sweep
            print(sweep(db)); return 0
        if cmd == "seed-personas":
            from app.services.personas.seed import seed_personas
            print(f"Added {seed_personas(db)} persona(s)"); return 0
        if cmd == "eval-models":
            return eval_models(db)
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main())
