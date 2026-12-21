#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

usage() {
  printf 'Usage: sudo %s <production-hostname> <tls-fullchain.pem> <tls-private-key.pem> [repository-root]\n' "$0" >&2
  exit 64
}
[[ $# -ge 3 && $# -le 4 ]] || usage
DOMAIN=$1
CERT_INPUT=$2
KEY_INPUT=$3
SOURCE_INPUT=${4:-$(pwd)}
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ && "$DOMAIN" != *..* && "$DOMAIN" != .* && "$DOMAIN" != *. ]] || { echo "Invalid production hostname." >&2; exit 65; }
[[ $EUID -eq 0 ]] || { echo "Run with sudo/root." >&2; exit 77; }
for command_name in systemctl openssl curl ss python3 install realpath cmp; do
  command -v "$command_name" >/dev/null || { echo "Required command missing: $command_name" >&2; exit 69; }
done
systemctl show-environment >/dev/null 2>&1 || { echo "systemd manager is unavailable." >&2; exit 69; }

SOURCE_DIR=$(cd "$SOURCE_INPUT" && pwd -P)
CERT=$(realpath "$CERT_INPUT")
KEY=$(realpath "$KEY_INPUT")
[[ -f "$SOURCE_DIR/src/ulpa/http_api.py" && -f "$SOURCE_DIR/src/ulpa/contracts.py" && -f "$SOURCE_DIR/src/ulpa/ledger.py" ]] || { echo "Source tree is not a complete ULPA package." >&2; exit 66; }
[[ -f "$SOURCE_DIR/src/ulpa/dashboard/index.html" && -f "$SOURCE_DIR/src/ulpa/dashboard/app.js" && -f "$SOURCE_DIR/deploy/production/ulpa.service" ]] || { echo "Dashboard or systemd service artifact missing." >&2; exit 66; }
[[ -r "$CERT" && -r "$KEY" ]] || { echo "TLS certificate/private key must be readable." >&2; exit 66; }
python3 -c 'import sys, venv, ensurepip; raise SystemExit(0 if sys.version_info >= (3,11) else 1)' || { echo "Python 3.11+, venv, and ensurepip are required." >&2; exit 69; }

# Preflight every non-mutating condition before touching production paths.
openssl x509 -in "$CERT" -noout -checkhost "$DOMAIN" >/dev/null
openssl x509 -in "$CERT" -noout -checkend 0 >/dev/null
openssl pkey -in "$KEY" -noout -passin pass: >/dev/null 2>&1 || { echo "Private key must be valid and non-encrypted for unattended systemd startup." >&2; exit 66; }
PREFLIGHT_DIR=$(mktemp -d)
trap 'rm -rf "$PREFLIGHT_DIR"' EXIT
openssl x509 -in "$CERT" -pubkey -noout > "$PREFLIGHT_DIR/cert.pub"
openssl pkey -in "$KEY" -pubout -passin pass: > "$PREFLIGHT_DIR/key.pub"
cmp -s "$PREFLIGHT_DIR/cert.pub" "$PREFLIGHT_DIR/key.pub" || { echo "TLS certificate and private key do not match." >&2; exit 66; }
if ss -ltnH '( sport = :443 )' | grep -q .; then
  echo "TCP 443 is occupied. No production files or services were changed." >&2
  exit 69
fi
if systemctl is-active --quiet ulpa.service; then
  echo "ulpa.service is active but has no visible TCP 443 listener; refusing ambiguous replacement." >&2
  exit 69
fi

STATE_DIR=$(mktemp -d /var/tmp/ulpa-install.XXXXXX)
ROLLBACK_NEEDED=0
CURL_CONFIG=""
ENV_TMP=""
STAGING=""
HAD_CURRENT=0
HAD_CERT=0
HAD_KEY=0
HAD_ENV=0
HAD_UNIT=0
WAS_ENABLED=0
WAS_ACTIVE=0
if [[ -L /opt/ulpa/current ]]; then HAD_CURRENT=1; readlink /opt/ulpa/current > "$STATE_DIR/current.target"; fi
if [[ -f /etc/ulpa/tls/fullchain.pem ]]; then HAD_CERT=1; cp -a /etc/ulpa/tls/fullchain.pem "$STATE_DIR/fullchain.pem"; fi
if [[ -f /etc/ulpa/tls/privkey.pem ]]; then HAD_KEY=1; cp -a /etc/ulpa/tls/privkey.pem "$STATE_DIR/privkey.pem"; fi
if [[ -f /etc/ulpa/ulpa.env ]]; then HAD_ENV=1; cp -a /etc/ulpa/ulpa.env "$STATE_DIR/ulpa.env"; fi
if [[ -f /etc/systemd/system/ulpa.service ]]; then HAD_UNIT=1; cp -a /etc/systemd/system/ulpa.service "$STATE_DIR/ulpa.service"; fi
systemctl is-enabled --quiet ulpa.service && WAS_ENABLED=1 || true
systemctl is-active --quiet ulpa.service && WAS_ACTIVE=1 || true

rollback() {
  local rc=$?
  if (( rc != 0 && ROLLBACK_NEEDED )); then
    echo "INSTALL_FAILED_ROLLBACK=STARTED" >&2
    systemctl stop ulpa.service >/dev/null 2>&1 || true
    if (( HAD_CERT )); then install -o root -g ulpa -m 0644 "$STATE_DIR/fullchain.pem" /etc/ulpa/tls/fullchain.pem; else rm -f /etc/ulpa/tls/fullchain.pem; fi
    if (( HAD_KEY )); then install -o root -g ulpa -m 0640 "$STATE_DIR/privkey.pem" /etc/ulpa/tls/privkey.pem; else rm -f /etc/ulpa/tls/privkey.pem; fi
    if (( HAD_ENV )); then install -o root -g ulpa -m 0640 "$STATE_DIR/ulpa.env" /etc/ulpa/ulpa.env; else rm -f /etc/ulpa/ulpa.env; fi
    if (( HAD_UNIT )); then install -o root -g root -m 0644 "$STATE_DIR/ulpa.service" /etc/systemd/system/ulpa.service; else rm -f /etc/systemd/system/ulpa.service; fi
    if (( HAD_CURRENT )); then ln -sfn "$(cat "$STATE_DIR/current.target")" /opt/ulpa/current; else rm -f /opt/ulpa/current; fi
    systemctl daemon-reload >/dev/null 2>&1 || true
    if (( WAS_ENABLED )); then systemctl enable ulpa.service >/dev/null 2>&1 || true; else systemctl disable ulpa.service >/dev/null 2>&1 || true; fi
    if (( WAS_ACTIVE )); then systemctl start ulpa.service >/dev/null 2>&1 || true; fi
    echo "INSTALL_FAILED_ROLLBACK=ATTEMPTED" >&2
  fi
  [[ -z "$CURL_CONFIG" ]] || rm -f "$CURL_CONFIG"
  [[ -z "$ENV_TMP" ]] || rm -f "$ENV_TMP"
  [[ -z "$STAGING" ]] || rm -rf "$STAGING"
  rm -rf "$STATE_DIR" "$PREFLIGHT_DIR"
  exit "$rc"
}
trap rollback EXIT
ROLLBACK_NEEDED=1

install -d -m 0755 /opt/ulpa/releases /etc/ulpa/tls /var/lib/ulpa
if ! id ulpa >/dev/null 2>&1; then
  useradd --system --user-group --home-dir /var/lib/ulpa --no-create-home --shell /usr/sbin/nologin ulpa
fi
chown -R ulpa:ulpa /var/lib/ulpa
chmod 0750 /var/lib/ulpa

RELEASE="/opt/ulpa/releases/$(date -u +%Y%m%dT%H%M%SZ)-$$"
STAGING="$RELEASE.staging"
install -d -m 0755 "$STAGING/src"
cp -a "$SOURCE_DIR/src/ulpa" "$STAGING/src/ulpa"
python3 -m venv "$STAGING/.venv"
"$STAGING/.venv/bin/python" -m pip install --disable-pip-version-check --no-input --only-binary=:all: "blake3>=1.0,<2.0"
chown -R root:root "$STAGING"
chmod -R go-w "$STAGING"
mv "$STAGING" "$RELEASE"

TOKEN=""
if [[ -s /etc/ulpa/ulpa.env ]]; then TOKEN=$(sed -n 's/^ULPA_API_TOKEN=//p' /etc/ulpa/ulpa.env); fi
if [[ -z "$TOKEN" ]]; then TOKEN=$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))'); fi
[[ "$TOKEN" =~ ^[A-Za-z0-9_-]{32,}$ ]] || { echo "Existing ULPA_API_TOKEN is malformed or shorter than 32 bytes." >&2; exit 66; }
ENV_TMP=$(mktemp /etc/ulpa/ulpa.env.XXXXXX)
printf 'ULPA_API_HOST=0.0.0.0\nULPA_API_PORT=443\nULPA_ALLOWED_HOSTS=%s\nULPA_TLS_CERT_FILE=/etc/ulpa/tls/fullchain.pem\nULPA_TLS_KEY_FILE=/etc/ulpa/tls/privkey.pem\nULPA_LEDGER_PATH=/var/lib/ulpa/invocations.jsonl\nULPA_API_TOKEN=%s\n' "$DOMAIN" "$TOKEN" > "$ENV_TMP"
unset TOKEN
install -o root -g ulpa -m 0640 "$CERT" /etc/ulpa/tls/fullchain.pem.new
install -o root -g ulpa -m 0640 "$KEY" /etc/ulpa/tls/privkey.pem.new
mv -f /etc/ulpa/tls/fullchain.pem.new /etc/ulpa/tls/fullchain.pem
mv -f /etc/ulpa/tls/privkey.pem.new /etc/ulpa/tls/privkey.pem
install -o root -g ulpa -m 0640 "$ENV_TMP" /etc/ulpa/ulpa.env
rm -f "$ENV_TMP"
ln -sfn "$RELEASE" /opt/ulpa/current.new
mv -Tf /opt/ulpa/current.new /opt/ulpa/current
install -o root -g root -m 0644 "$SOURCE_DIR/deploy/production/ulpa.service" /etc/systemd/system/ulpa.service

systemctl daemon-reload
systemctl enable --now ulpa.service
systemctl is-active --quiet ulpa.service
LISTENERS=$(ss -ltnH '( sport = :443 )')
[[ -n "$LISTENERS" ]] || { echo "Service is active but no TCP 443 listener exists." >&2; exit 70; }
grep -Eq '(^|[[:space:]])(0\.0\.0\.0|\*):443([[:space:]]|$)' <<< "$LISTENERS" || { echo "TCP 443 is not bound to the configured public interface." >&2; exit 70; }
UNIT_PROPERTIES=$(systemctl show ulpa.service -p User -p AmbientCapabilities -p CapabilityBoundingSet --value)
grep -q '^ulpa$' <<< "$UNIT_PROPERTIES" || { echo "Service is not running as the unprivileged ulpa user." >&2; exit 70; }
grep -qi 'cap_net_bind_service' <<< "$UNIT_PROPERTIES" || { echo "CAP_NET_BIND_SERVICE is not configured." >&2; exit 70; }
PID=$(systemctl show ulpa.service -p MainPID --value)
[[ "$PID" =~ ^[1-9][0-9]*$ && -r "/proc/$PID/status" ]] || { echo "ULPA service process is not inspectable." >&2; exit 70; }
python3 - "$PID" <<'PY'
import re, sys
status = open(f"/proc/{sys.argv[1]}/status", encoding="ascii").read()
match = re.search(r"^CapEff:\s*([0-9a-fA-F]+)$", status, re.M)
if not match or not (int(match.group(1), 16) & (1 << 10)):
    raise SystemExit("CAP_NET_BIND_SERVICE is not effective in the running service process.")
PY

TOKEN=$(sed -n 's/^ULPA_API_TOKEN=//p' /etc/ulpa/ulpa.env)
CURL_CONFIG=$(mktemp)
chmod 0600 "$CURL_CONFIG"
printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" > "$CURL_CONFIG"
unset TOKEN
curl --config "$CURL_CONFIG" --fail --silent --show-error --connect-timeout 5 --max-time 20 --resolve "$DOMAIN:443:127.0.0.1" "https://$DOMAIN/health" | python3 -c 'import json,sys; d=json.load(sys.stdin); assert d.get("state") == "READY" and d.get("service") == "ULPA"'
rm -f "$CURL_CONFIG"
ROLLBACK_NEEDED=0
printf 'INSTALL_RESULT=PASS\n'
printf 'SERVICE_ACTIVE=PASS\n'
printf 'NETWORK_BIND_0_0_0_0_443=PASS\n'
printf 'UNPRIVILEGED_SERVICE_ACCOUNT=PASS\n'
printf 'CAP_NET_BIND_SERVICE_EFFECTIVE=PASS\n'
printf 'LOCAL_CERTIFICATE_VERIFIED_TLS_HEALTH=PASS\n'
printf 'PUBLIC_DNS_AND_EXTERNAL_TLS=NOT_RUN (run deploy/production/verify-public.sh from an independent network)\n'
printf 'Ledger: /var/lib/ulpa/invocations.jsonl\n'
