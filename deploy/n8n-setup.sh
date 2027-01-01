#!/bin/sh
# Nạp credential và workflow vào n8n. Chạy trong thư mục dự án: sh deploy/n8n-setup.sh
set -eu
cd "$(dirname "$0")/.."
TOKEN=$(grep '^APP_API_TOKEN=' .env | cut -d= -f2- | tr -d '\r')
[ -n "$TOKEN" ] || { echo "Thiếu APP_API_TOKEN trong .env"; exit 1; }
umask 077
TMP=$(mktemp)
trap 'rm -f "$TMP"; docker compose exec -T n8n rm -f /tmp/cred.json 2>/dev/null || true' EXIT
printf '[{"id":"autopostApiCred","name":"Autopost API","type":"httpHeaderAuth","data":{"name":"Authorization","value":"Bearer %s"}}]' "$TOKEN" > "$TMP"
docker compose exec -T n8n sh -c 'umask 077; cat > /tmp/cred.json' < "$TMP"
docker compose exec -T n8n n8n import:credentials --input=/tmp/cred.json
docker compose exec -T n8n n8n import:workflow --input=/workflows/autopost.json
echo "Xong. Mở n8n, vào 'Autopost - Hẹn giờ' và bấm Publish."
