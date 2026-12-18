#!/usr/bin/env bash
# Prove a backup can actually be restored: decrypt it, restore into a THROWAWAY database, run sanity checks, drop it.
# Usage: BACKUP_PASSPHRASE=... PGHOST=... PGUSER=... PGPASSWORD=... restore-test.sh /path/vedic-<stamp>.dump.gpg
# The PG user needs CREATEDB. Never point this at the production database name.
set -euo pipefail
file="${1:?usage: restore-test.sh <backup.dump.gpg>}"
: "${BACKUP_PASSPHRASE:?}"
scratch="vedic_restore_test_$$"
cleanup() { dropdb --if-exists "$scratch" >/dev/null 2>&1 || true; rm -f "$tmp"; }
tmp=$(mktemp); trap cleanup EXIT
gpg --batch --yes --pinentry-mode loopback --passphrase "$BACKUP_PASSPHRASE" -d "$file" > "$tmp"
createdb "$scratch"
pg_restore --no-owner --dbname "$scratch" "$tmp"
users=$(psql -At -d "$scratch" -c "select count(*) from users")
ledger=$(psql -At -d "$scratch" -c "select count(*) from wallet_transactions")
mism=$(psql -At -d "$scratch" -c "select count(*) from wallets w where w.balance_paise <> coalesce((select sum(amount_paise) from wallet_transactions t where t.wallet_id=w.id),0)")
echo "restored OK: users=$users ledger_rows=$ledger wallet_balance_mismatches=$mism"
[ "$mism" = "0" ] || { echo "LEDGER MISMATCH in restored backup" >&2; exit 1; }
