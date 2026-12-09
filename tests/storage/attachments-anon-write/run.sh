#!/usr/bin/env bash
# Verifies supabase/migrations/202612090001_attachments_block_anon_write.sql in a throwaway
# postgres:17 container (needs Docker). Never connects to a remote project.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../../.." && pwd)"
MIG="$ROOT/supabase/migrations/202612090001_attachments_block_anon_write.sql"
NAME="bf-attachments-test-$$"
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT
docker run -d --name "$NAME" -e POSTGRES_PASSWORD=test -v "$HERE:/t:ro" -v "$MIG:/m.sql:ro" postgres:17 >/dev/null
for _ in $(seq 1 30); do docker exec "$NAME" pg_isready -U postgres -q && break; sleep 1; done
P() { docker exec "$NAME" psql -U postgres -q -X -A -t "$@"; }
fails=0
check() { if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1: expected [$3] got [$2]"; fails=$((fails+1)); fi; }
reset() {
  P -c "DROP SCHEMA IF EXISTS storage CASCADE; DROP SCHEMA IF EXISTS auth CASCADE; DROP ROLE IF EXISTS anon; DROP ROLE IF EXISTS authenticated; DROP ROLE IF EXISTS service_role;" >/dev/null 2>&1
  P -v ON_ERROR_STOP=1 -f /t/setup.sql
}
probe() { P -v who="$1" -v tag="$2" -f /t/probe.sql 2>&1 | tr '\n' ';'; }
public_writes() { P -c "SELECT count(*) FROM pg_policies WHERE schemaname='storage' AND policyname IN ('Allow upload to attachments','Allow delete from attachments')"; }

reset
check "before: anon can upload and delete" "$(probe anon before)" "before|anon|3;anon|deleted_own|2;"
P -v ON_ERROR_STOP=1 -f /m.sql
check "apply: public write policies dropped" "$(public_writes)" "0"
P -v ON_ERROR_STOP=1 -f /m.sql 2>/dev/null
check "re-apply is a no-op" "$(public_writes)" "0"
anon_after="$(probe anon after)"
check "after: anon reads, cannot upload or delete" \
  "$(echo "$anon_after" | grep -o 'after|anon|3\|row-level security\|deleted_own|0' | tr '\n' ',')" \
  "after|anon|3,row-level security,row-level security,deleted_own|0,"
check "after: authenticated (jihyebok) can upload and delete" "$(probe authenticated after)" "after|authenticated|3;authenticated|deleted_own|2;"
check "after: service_role (local UI server) can upload and delete" "$(probe service_role after)" "after|service_role|3;service_role|deleted_own|2;"
check "after: anon cannot delete existing files" \
  "$(P -c "SET request.jwt.claim.role='anon'; SET ROLE anon; WITH d AS (DELETE FROM storage.objects WHERE bucket_id='attachments' RETURNING 1) SELECT count(*) FROM d;")" "0"
check "after: public read policies kept" \
  "$(P -c "SELECT count(*) FROM pg_policies WHERE schemaname='storage' AND policyname IN ('attachments public read','Public read access for attachments')")" "2"

reset
P -c 'DROP POLICY "attachments auth delete" ON storage.objects' >/dev/null
out="$(P -v ON_ERROR_STOP=1 -f /m.sql 2>&1 || true)"
check "guard: stops when jihyebok auth policy is missing" "$(echo "$out" | grep -c 'authenticated policies missing')|$(public_writes)" "1|2"

reset
P -c "CREATE POLICY \"x anon update\" ON storage.objects FOR UPDATE TO anon USING (bucket_id = 'attachments')" >/dev/null
out="$(P -v ON_ERROR_STOP=1 -f /m.sql 2>&1 || true)"
check "guard: stops when another anon write policy remains" "$(echo "$out" | grep -c 'anon-writable policies remain')|$(public_writes)" "1|2"

# Shapes a string match would miss (CodeRabbit PR #46): each must stop the migration.
for spec in \
  "anon delete all|FOR DELETE TO anon USING (true)" \
  "anon insert in-list|FOR INSERT TO anon WITH CHECK (bucket_id IN ('attachments','x'))" \
  "public insert or-auth|FOR INSERT WITH CHECK (bucket_id = 'attachments' OR auth.role() = 'authenticated')" \
  "anon delete not-other|FOR DELETE TO anon USING (NOT (bucket_id = 'x'))" \
  "anon all split-check|FOR ALL TO anon USING (bucket_id = 'uploads') WITH CHECK (true)"; do
  label="${spec%%|*}"; body="${spec#*|}"
  reset
  P -c "CREATE POLICY \"$label\" ON storage.objects $body" >/dev/null
  out="$(P -v ON_ERROR_STOP=1 -f /m.sql 2>&1 || true)"
  check "guard: stops on '$label'" "$(echo "$out" | grep -c "anon-writable policies remain ($label)")|$(public_writes)" "1|2"
done

[ "$fails" -eq 0 ] && echo "ALL PASS" || { echo "$fails FAILED"; exit 1; }
