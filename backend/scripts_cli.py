"""Admin CLI.  Usage (from backend/):
  python scripts_cli.py make-admin user@example.com
  python scripts_cli.py seed-sources
  python scripts_cli.py seed-personas
  python scripts_cli.py reconcile        (daily + after incidents: settles missed payments, checks the ledger)
  python scripts_cli.py sweep            (run every ~30s from cron/systemd: ends idle/exhausted consultations)
  python scripts_cli.py eval-models      (needs GEMINI_API_KEY; compares the default and escalation routes)
  python scripts_cli.py cleanup-orphan-devices   (removes guest accounts left half-created, with no wallet; add --yes to apply)
  python scripts_cli.py list-devices   (newest registered devices, to find your phone's id)
  python scripts_cli.py reset-device <device_id> [--yes]   (testing: forget a device so the app can register it again as a new account)
  python scripts_cli.py export-openapi [path]   (user-facing API spec for the Android/iOS apps; default ../docs/openapi-mobile.json)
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
    if cmd == "export-openapi":
        import json
        from pathlib import Path
        from app.main import app
        spec = app.openapi()
        spec["paths"] = {p: v for p, v in spec["paths"].items() if "/admin/" not in p}  # staff-only routes stay out of the app spec
        out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "docs" / "openapi-mobile.json"
        out.write_text(json.dumps(spec, indent=1), encoding="utf-8")
        print(f"Wrote {len(spec['paths'])} paths to {out}"); return 0
    with SessionLocal() as db:
        if cmd == "make-admin" and len(sys.argv) == 3:
            u = db.scalar(select(User).where(User.email == sys.argv[2].lower()))
            if not u:
                print("No such user"); return 1
            u.role = "admin"; db.commit(); print(f"{u.email} is now admin"); return 0
        if cmd == "cleanup-orphan-devices":
            from sqlalchemy import delete
            from app.models import UserDevice, Wallet
            ids = db.scalars(select(UserDevice.user_id).where(UserDevice.user_id.not_in(select(Wallet.user_id)))).all()
            print(f"{len(ids)} guest account(s) with a device but no wallet")
            if ids and "--yes" in sys.argv:
                db.execute(delete(UserDevice).where(UserDevice.user_id.in_(ids)))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit(); print("Deleted")
            elif ids:
                print("Run again with --yes to delete them")
            return 0
        if cmd == "list-devices":
            from app.models import UserDevice, Wallet
            for d in db.scalars(select(UserDevice).order_by(UserDevice.created_at.desc()).limit(15)):
                w = db.scalar(select(Wallet).where(Wallet.user_id == d.user_id))
                print(f"{d.device_id}  | created {str(d.created_at)[:19]} | last seen {str(d.last_seen_at)[:19]} | tokens {w.tokens if w else '-'}")
            return 0
        if cmd == "reset-device" and len(sys.argv) >= 3:
            from sqlalchemy import delete
            from app.models import UserDevice, Wallet
            d = db.scalar(select(UserDevice).where(UserDevice.device_id == sys.argv[2]))
            if not d:
                print("No such device id"); return 1
            w = db.scalar(select(Wallet).where(Wallet.user_id == d.user_id))
            print(f"device {d.device_id}: registered {d.created_at}, tokens={w.tokens if w else 0}, balance_paise={w.balance_paise if w else 0}")
            if "--yes" not in sys.argv:
                print("Run again with --yes to forget this device (its old account and wallet stay in the database, unreachable)"); return 0
            db.execute(delete(UserDevice).where(UserDevice.id == d.id))
            db.commit(); print("Done. The app can now register this device again and gets a fresh account.")
            return 0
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
