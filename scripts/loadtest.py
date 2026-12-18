"""HTTP load test for a STAGING deployment (never run it against production data you care about).

Each virtual user registers, saves a birth profile, then loops over typical read endpoints for the duration.
Reports per-endpoint count, error rate and p50/p95/p99 latency, and exits 1 if the error rate or p95 exceed limits.

  python scripts/loadtest.py --base https://staging.example/api/v1 --users 50 --duration 60

Notes
- Registration is rate limited per IP (10/hour by default). For a load run, start the STAGING API with
  RATE_LIMIT_ENABLED=false, or the test will measure the limiter instead of the app.
- It does not call Gemini or Razorpay, so it measures the app + database, not the AI path.
- Numbers from SQLite or a laptop say nothing about production capacity. Run it on a staging box that matches the VPS.
"""
import argparse
import asyncio
import statistics
import sys
import time
import uuid
from collections import defaultdict

import httpx

PROFILE = {"name": "Load Test", "date_of_birth": "1990-05-15", "time_of_birth": "10:30:00", "place_name": "Pune, India",
           "latitude": 18.5204, "longitude": 73.8567, "timezone": "Asia/Kolkata"}


async def user(base: str, n: int, deadline: float, stats: dict, errors: dict) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=30) as c:
        async def call(name, method, url, **kw):
            t = time.perf_counter()
            try:
                r = await c.request(method, url, **kw)
                ok = r.status_code < 400
                code = r.status_code
            except httpx.HTTPError as e:
                r, ok, code = None, False, type(e).__name__
            stats[name].append(time.perf_counter() - t)
            if not ok:
                errors[name][code] += 1
            return r

        tag = uuid.uuid4().hex[:10]
        r = await call("register", "POST", "/auth/register", json={
            "full_name": f"Load {n}", "email": f"load-{tag}@example.com", "password": "loadtest-pass-123",
            "accepted_terms": True, "accepted_ai_disclosure": True})
        if r is None or r.status_code != 201:
            return
        h = {"Authorization": f"Bearer {r.json()['access_token']}"}
        r = await call("create_profile", "POST", "/birth-profiles", json=PROFILE, headers=h)
        if r is None or r.status_code != 201:
            return
        pid = r.json()["id"]
        while time.perf_counter() < deadline:
            await call("astrologers", "GET", "/astrologers")
            await call("me", "GET", "/users/me", headers=h)
            await call("wallet", "GET", "/wallet", headers=h)
            await call("kundali", "GET", f"/kundali/{pid}", headers=h)
            await call("dasha", "GET", f"/kundali/{pid}/dasha", headers=h)
            await call("horoscope", "GET", f"/horoscope/daily?profile_id={pid}", headers=h)
            await call("panchang", "GET", "/horoscope/panchang?latitude=18.52&longitude=73.85&timezone=Asia/Kolkata")
            await asyncio.sleep(0.2)


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))] * 1000


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="API base incl. /api/v1")
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--duration", type=int, default=30)
    ap.add_argument("--max-error-rate", type=float, default=0.01)
    ap.add_argument("--max-p95-ms", type=float, default=1500)
    a = ap.parse_args()
    stats: dict = defaultdict(list)
    errors: dict = defaultdict(lambda: defaultdict(int))
    deadline = time.perf_counter() + a.duration
    t0 = time.perf_counter()
    await asyncio.gather(*(user(a.base, i, deadline, stats, errors) for i in range(a.users)))
    wall = time.perf_counter() - t0
    total = sum(len(v) for v in stats.values())
    failed = sum(sum(e.values()) for e in errors.values())
    print(f"{a.users} users, {wall:.0f}s, {total} requests ({total / wall:.1f} req/s), {failed} errors")
    print(f"{'endpoint':<16}{'n':>7}{'err':>6}{'p50':>8}{'p95':>8}{'p99':>8}   (ms)")
    worst_p95 = 0.0
    for name, xs in sorted(stats.items()):
        e = sum(errors[name].values())
        p95 = pct(xs, 0.95)
        worst_p95 = max(worst_p95, p95) if name not in ("register", "create_profile") else worst_p95  # one-time setup; hashing is meant to be slow
        print(f"{name:<16}{len(xs):>7}{e:>6}{statistics.median(xs) * 1000:>8.0f}{p95:>8.0f}{pct(xs, 0.99):>8.0f}")
        if e:
            print(f"   errors: {dict(errors[name])}")
    rate = failed / total if total else 1.0
    bad = rate > a.max_error_rate or worst_p95 > a.max_p95_ms
    print(f"error rate {rate:.2%} (limit {a.max_error_rate:.0%}), worst steady-state p95 {worst_p95:.0f} ms (limit {a.max_p95_ms:.0f})")
    print("RESULT:", "FAIL" if bad else "PASS")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
