#!/bin/bash
# Sent over SSH on stdin. All paths refer to this Compose project.
set -euo pipefail
umask 077
cd /opt/eao-map/current
stage=$1
[[ "$stage" =~ ^/opt/eao-map/\.incoming-[0-9a-f]{24}$ ]]
exec 9>../.deploy.lock
flock -n 9
echo "$2  $stage/image.tar.gz" | sha256sum --check -
echo "$3  $stage/docker-compose.prod.yml" | sha256sum --check -
docker load -i "$stage/image.tar.gz"
[[ "$(docker image inspect -f '{{.Id}}' eao-map:candidate)" == "$4" ]]
compose() { docker compose --env-file .env -p eao -f "$1" "${@:2}"; }
file=docker-compose.prod.yml
compose "$stage/$file" config -q
docker run --network none --rm eao-map:candidate python -c '
from pathlib import Path
from app.frontend_service import create_app
from app.svg_assets import render_template
if any(p.suffix in {".py", ".ts", ".tsx", ".map", ".tpl"} for p in Path("/app").rglob("*")):
    raise SystemExit("Unexpected source file in release")
create_app().jinja_env.get_template("admin/login.html")
render_template("document.svg.tpl", {})
'

# The previous compose file also works for the one-time migration from local builds.
cp "$file" "$stage/previous.yml"
previous=$(docker image inspect -f '{{.Id}}' eao-map:release 2>/dev/null || true)
if [[ -n "$previous" && "$previous" != "$4" ]]; then
    docker tag "$previous" eao-map:previous
    cp "$file" ../previous-compose.yml
fi
rollback() {
    trap - ERR
    echo "Activation failed. Restoring previous release." >&2
    cp "$stage/previous.yml" "$file"
    if [[ -n "$previous" ]]; then docker tag "$previous" eao-map:release; fi
    compose "$file" up -d --no-build --wait --wait-timeout 150
    exit 1
}
trap rollback ERR
docker tag eao-map:candidate eao-map:release
mv "$stage/$file" "$file"
compose "$file" up -d --no-build --wait --wait-timeout 150
for service in db backend frontend; do
    id=$(compose "$file" ps -q "$service")
    [[ "$(docker inspect -f '{{.Image}}' "$id")" == "$4" ]]
done
for path in / /admin/ /sw.js /api/public/objects; do
    curl -fsS --max-time 12 --resolve map-eao-er.online:443:127.0.0.1 "https://map-eao-er.online$path" -o /dev/null
done
trap - ERR
docker image rm eao-map:candidate >/dev/null
echo "Active release: $4"
