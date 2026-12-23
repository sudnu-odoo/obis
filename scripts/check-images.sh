#!/usr/bin/env bash
# Builds every Odoo runtime image from src/odoo_ai/runtime/image (bump its REVISION
# with any change) and proves each one works the way the app uses it: as the person's
# uid, with the source mounted read-only, against postgres:16. Prints one PASS/FAIL line per version at the end.
#
#   scripts/check-images.sh [/path/to/folder-with-<version>/odoo] [versions...]
#
# The folder defaults to ~/odev/worktrees; versions default to 16.0 to 20.0.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RECIPE="$ROOT/src/odoo_ai/runtime/image"
SOURCES="${1:-$HOME/odev/worktrees}"
shift || true
VERSIONS=("${@:-16.0 17.0 18.0 19.0 20.0}")
read -r -a VERSIONS <<<"${VERSIONS[*]}"
NET=odoo-ai-check
PG=odoo-ai-check-postgres
LOGS="$(mktemp -d)"
declare -A RESULT

ubuntu_for() { [[ "${1%%.*}" -le 17 ]] && echo jammy || echo noble; }

cleanup() {
  docker rm -f "$PG" >/dev/null 2>&1
  docker network rm "$NET" >/dev/null 2>&1
}
trap cleanup EXIT

cleanup
docker network create "$NET" >/dev/null
docker run -d --name "$PG" --network "$NET" -e POSTGRES_USER=odoo -e POSTGRES_PASSWORD=odoo \
  -e POSTGRES_DB=postgres postgres:16 >/dev/null
until docker exec "$PG" pg_isready -U odoo -q; do sleep 1; done

for v in "${VERSIONS[@]}"; do
  src="$SOURCES/$v/odoo"
  log="$LOGS/$v.log"
  tag="odoo-ai-runtime-check:$v"
  if [[ ! -f "$src/odoo-bin" ]]; then
    RESULT[$v]="SKIP  no source at $src"
    continue
  fi
  echo "== $v: building ($(ubuntu_for "$v"))"
  context="$(mktemp -d)"
  cp "$RECIPE/Dockerfile" "$src/requirements.txt" "$context/"
  if ! docker build -q --build-arg VERSION="$v" --build-arg UBUNTU="$(ubuntu_for "$v")" \
    -t "$tag" "$context" >"$log" 2>&1; then
    RESULT[$v]="FAIL  build (see $log)"
    rm -rf "$context"
    continue
  fi
  rm -rf "$context"

  echo "== $v: installing sale_management"
  data="$(mktemp -d)"
  db="check_${v//[.-]/_}"
  if ! docker run --rm --network "$NET" --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e USER=odoo -e LOGNAME=odoo \
    -v "$src:/odoo/community:ro" -v "$data:/odoo/data" "$tag" \
    python3 /odoo/community/odoo-bin -d "$db" --addons-path /odoo/community/addons \
    --data-dir /odoo/data --db_host="$PG" --db_port=5432 --db_user=odoo --db_password=odoo \
    -i sale_management --without-demo=all --stop-after-init --log-level=warn >>"$log" 2>&1; then
    RESULT[$v]="FAIL  odoo exited with an error (see $log)"
  elif grep -qE " (ERROR|CRITICAL) " "$log"; then
    RESULT[$v]="FAIL  odoo logged errors (see $log)"
  elif ! docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp "$tag" \
    sh -c 'echo "<h1>ok</h1>" > /tmp/a.html && wkhtmltopdf -q /tmp/a.html /tmp/a.pdf && test -s /tmp/a.pdf' \
    >>"$log" 2>&1; then
    RESULT[$v]="FAIL  PDF printing (see $log)"
  else
    RESULT[$v]="PASS"
  fi
  docker exec "$PG" dropdb -U odoo --if-exists "$db" >/dev/null 2>&1
  rm -rf "$data"
done

echo
echo "Results (logs in $LOGS):"
for v in "${VERSIONS[@]}"; do echo "  $v  ${RESULT[$v]}"; done
