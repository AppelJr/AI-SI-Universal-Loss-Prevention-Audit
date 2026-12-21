#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

usage() {
  printf 'Usage: sudo %s <public-hostname> <tls-certificate.pem> <tls-private-key.pem> [repository-root]\n' "$0" >&2
  exit 64
}
[[ $# -ge 3 && $# -le 4 ]] || usage
DOMAIN=$1
CERT_INPUT=$2
KEY_INPUT=$3
SOURCE_INPUT=${4:-$(pwd)}

[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ && "$DOMAIN" != *..* && "$DOMAIN" != .* && "$DOMAIN" != *. ]] || {
  echo "Invalid public hostname." >&2; exit 65;
}
[[ $EUID -eq 0 ]] || { echo "Run with sudo/root." >&2; exit 77; }
command -v nginx >/dev/null || { echo "nginx is required." >&2; exit 69; }
command -v systemctl >/dev/null || { echo "systemd is required." >&2; exit 69; }
command -v openssl >/dev/null || { echo "openssl is required." >&2; exit 69; }
command -v curl >/dev/null || { echo "curl is required." >&2; exit 69; }

SOURCE_DIR=$(cd "$SOURCE_INPUT" && pwd -P)
CERT=$(realpath "$CERT_INPUT")
KEY=$(realpath "$KEY_INPUT")
[[ -f "$SOURCE_DIR/src/ulpa/http_api.py" && -f "$SOURCE_DIR/src/ulpa/contracts.py" && -f "$SOURCE_DIR/src/ulpa/ledger.py" ]] || {
  echo "Source tree is not a complete ULPA package." >&2; exit 66;
}
[[ -r "$CERT" && -r "$KEY" ]] || { echo "TLS certificate/private key must be readable." >&2; exit 66; }
[[ "$CERT" =~ ^/[A-Za-z0-9_./+-]+$ && "$KEY" =~ ^/[A-Za-z0-9_./+-]+$ ]] || {
  echo "TLS file paths contain characters unsafe for Nginx configuration." >&2; exit 65;
}
python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)' || {
  echo "Python 3.11 or later is required." >&2; exit 69;
}
openssl x509 -in "$CERT" -noout -checkhost "$DOMAIN" >/dev/null
CERT_PUB=$(openssl x509 -in "$CERT" -pubkey -noout | openssl pkey -pubin -outform DER 2>/dev/null | openssl dgst -sha256)
KEY_PUB=$(openssl pkey -in "$KEY" -pubout -outform DER 2>/dev/null | openssl dgst -sha256)
[[ "$CERT_PUB" == "$KEY_PUB" ]] || { echo "TLS certificate and private key do not match." >&2; exit 66; }

install -d -m 0755 /opt/ulpa/releases /etc/ulpa /etc/nginx/sites-available /etc/nginx/sites-enabled /var/lib/ulpa
RELEASE="/opt/ulpa/releases/$(date -u +%Y%m%dT%H%M%SZ)-$$"
install -d -m 0755 "$RELEASE/src"
cp -a "$SOURCE_DIR/src/ulpa" "$RELEASE/src/ulpa"
chown -R root:root "$RELEASE"
chmod -R go-w "$RELEASE"

if ! id ulpa >/dev/null 2>&1; then
  useradd --system --home-dir /var/lib/ulpa --no-create-home --shell /usr/sbin/nologin ulpa
fi
chown -R ulpa:ulpa /var/lib/ulpa
chmod 0750 /var/lib/ulpa

ENV_FILE=/etc/ulpa/ulpa.env
TOKEN=""
if [[ -s "$ENV_FILE" ]]; then
  TOKEN=$(sed -n 's/^ULPA_API_TOKEN=//p' "$ENV_FILE")
fi
if [[ -z "$TOKEN" ]]; then
  TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')
fi
python3 - "$TOKEN" <<'PY'
import sys
token = sys.argv[1]
if len(token.encode("utf-8")) < 32 or not token.isascii() or not all(c.isalnum() or c in "_-" for c in token):
    raise SystemExit("Existing ULPA_API_TOKEN is malformed or shorter than 32 bytes.")
PY
ENV_TMP=$(mktemp)
printf 'ULPA_API_HOST=127.0.0.1\nULPA_API_PORT=9880\nULPA_LEDGER_PATH=/var/lib/ulpa/invocations.jsonl\nULPA_API_TOKEN=%s\n' "$TOKEN" > "$ENV_TMP"
unset TOKEN
install -o root -g ulpa -m 0640 "$ENV_TMP" "$ENV_FILE"
rm -f "$ENV_TMP"

ln -sfn "$RELEASE" /opt/ulpa/current
install -m 0644 "$SOURCE_DIR/deploy/production/ulpa.service" /etc/systemd/system/ulpa.service

NGINX_TMP=$(mktemp)
cat > "$NGINX_TMP" <<NGINX
server {
    listen 80;
    server_name $DOMAIN;
    return 308 https://\$host\$request_uri;
}

server {
    listen 443 ssl;
    server_name $DOMAIN;

    ssl_certificate $CERT;
    ssl_certificate_key $KEY;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_timeout 1d;
    ssl_session_cache shared:ULPA_TLS:10m;
    ssl_session_tickets off;

    client_max_body_size 64k;
    server_tokens off;

    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header Referrer-Policy "no-referrer" always;
    add_header X-Frame-Options "DENY" always;

    location / {
        proxy_pass http://127.0.0.1:9880;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Connection "";
        proxy_connect_timeout 5s;
        proxy_send_timeout 30s;
        proxy_read_timeout 30s;
        proxy_buffering off;
    }
}
NGINX
install -m 0644 "$NGINX_TMP" /etc/nginx/sites-available/ulpa.conf
rm -f "$NGINX_TMP"
ln -sfn /etc/nginx/sites-available/ulpa.conf /etc/nginx/sites-enabled/ulpa.conf

if ! nginx -T 2>&1 | grep -Fq "# configuration file /etc/nginx/sites-enabled/ulpa.conf:"; then
  echo "Nginx does not load sites-enabled; refusing to claim production ingress." >&2
  exit 69
fi
systemctl daemon-reload
nginx -t
systemctl enable --now nginx
systemctl enable --now ulpa.service
systemctl restart ulpa.service
systemctl reload nginx

set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a
curl --fail --silent --show-error --connect-timeout 5 --max-time 15 \
  -H "Authorization: Bearer $ULPA_API_TOKEN" \
  http://127.0.0.1:9880/health >/dev/null
curl --fail --silent --show-error --connect-timeout 5 --max-time 20 \
  -H "Authorization: Bearer $ULPA_API_TOKEN" \
  "https://$DOMAIN/health" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("state") == "READY" and d.get("service") == "ULPA"'
unset ULPA_API_TOKEN

printf 'ULPA production ingress verified: https://%s/\n' "$DOMAIN"
printf 'Internal service: 127.0.0.1:9880 (not publicly bound)\n'
printf 'Ledger: /var/lib/ulpa/invocations.jsonl\n'
printf 'Provider adapters, billing reconciliation, and signed SCAR retain their independent evidence-gate statuses.\n'
