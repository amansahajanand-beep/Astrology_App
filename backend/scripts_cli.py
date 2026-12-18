"""Admin CLI.  Usage (from backend/):
  python scripts_cli.py make-admin user@example.com
  python scripts_cli.py seed-sources
"""
import sys

from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import User
from app.services.knowledge.seed import seed_sources


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    with SessionLocal() as db:
        if cmd == "make-admin" and len(sys.argv) == 3:
            u = db.scalar(select(User).where(User.email == sys.argv[2].lower()))
            if not u:
                print("No such user"); return 1
            u.role = "admin"; db.commit(); print(f"{u.email} is now admin"); return 0
        if cmd == "seed-sources":
            print(f"Added {seed_sources(db)} source(s) (all unverified)"); return 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main())
