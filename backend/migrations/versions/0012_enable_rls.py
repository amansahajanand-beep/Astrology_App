"""enable row level security on every public table (Supabase hardening)

Supabase exposes the `public` schema through its REST API using the project's public anon key. A table
WITHOUT row level security is readable and writable by anyone holding that key. Enabling RLS with no
policies denies the anon/authenticated roles everything, while this app (which connects as the database
owner, which bypasses RLS) is unaffected. Harmless on plain PostgreSQL. Skipped on SQLite.

Tables created by later migrations must also be covered: re-run `python scripts_cli.py enable-rls`
or turn on Supabase's "automatically enable RLS" setting for new tables.

Revision ID: 0012
Revises: 0011
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0012'
down_revision: Union[str, Sequence[str], None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

ENABLE_ALL = """
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' LOOP
    EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', r.tablename);
  END LOOP;
END $$;
"""


def upgrade() -> None:
    if op.get_bind().dialect.name == 'postgresql':
        op.execute(ENABLE_ALL)


def downgrade() -> None:
    # Deliberately a no-op: turning RLS off again would re-expose the tables.
    pass
