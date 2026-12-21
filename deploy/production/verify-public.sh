#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

DOMAIN=\${1:-}
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ && "$DOMAIN" != *..* && "$DOMAIN" != .* && "$DOMAIN" != *. ]] || {
  echo "Usage: ULPA_PROBE_TOKEN=<secret> $0 <production-hostname>" >&2
  exit 64
}
: "\${ULPA_PROBE_TOKEN:?ULPA_PROBE_TOKEN is required through the environment}"
[[ "\${#ULPA_PROBE_TOKEN}" -ge 32 ]] || { echo "ULPA_PROBE_TOKEN must be at least 32 bytes." >&2; exit 65; }
for command_name in getent curl python3; do
  command -v "$command_name" >/dev/null || { echo "Required command missing: $command_name" >&2; exit 69; }
done

DNS_RESULTS=$(getent ahosts "$DOMAIN" || true)
[[ -n "$DNS_RESULTS" ]] || { echo "PUBLIC_DNS=FAIL" >&2; exit 1; }
DNS_RESULTS="$DNS_RESULTS" python3 - <<'PY'
import ipaddress, os
addresses = set()
for line in os.environ["DNS_RESULTS"].splitlines():
    fields = line.split()
    if fields:
        try:
            addresses.add(ipaddress.ip_address(fields[0]))
        except ValueError:
            pass
if not addresses:
    raise SystemExit("DNS returned no usable IP addresses")
if any(not address.is_global for address in addresses):
    raise SystemExit("DNS contains a non-public address; refusing public-ingress certification")
print("PUBLIC_DNS=PASS")
print("DNS_ADDRESS_COUNT=" + str(len(addresses)))
PY

CONFIG=$(mktemp)
trap 'rm -f "$CONFIG"' EXIT
chmod 0600 "$CONFIG"
printf 'header = "Authorization: Bearer %s"\n' "$ULPA_PROBE_TOKEN" > "$CONFIG"
unset ULPA_PROBE_TOKEN
RESPONSE=$(curl --config "$CONFIG" --fail --silent --show-error \
  --connect-timeout 8 --max-time 25 --tlsv1.2 --tls-max 1.3 \
  --write-out '\nHTTP_CODE=%{http_code}\nTLS_VERIFY=%{ssl_verify_result}\nREMOTE_IP=%{remote_ip}\nTLS_CONNECT_SECONDS=%{time_appconnect}\n' \
  "https://$DOMAIN/health")
BODY=\${RESPONSE%%$'\nHTTP_CODE='*}
META=\${RESPONSE#*$'\nHTTP_CODE='}
grep -q '^HTTP_CODE=200$' <<< "$META" || { echo "EXTERNAL_HTTPS=FAIL" >&2; exit 1; }
grep -q '^TLS_VERIFY=0$' <<< "$META" || { echo "CERTIFICATE_VALIDATION=FAIL" >&2; exit 1; }
grep -Eq '^REMOTE_IP=[0-9a-fA-F:.]+$' <<< "$META" || { echo "REMOTE_ENDPOINT=FAIL" >&2; exit 1; }
grep -Eq '^TLS_CONNECT_SECONDS=(0\.[0-9]+|[1-9][0-9]*\.[0-9]+)$' <<< "$META" || { echo "TLS_HANDSHAKE=FAIL" >&2; exit 1; }
BODY="$BODY" python3 - <<'PY'
import json, os
payload = json.loads(os.environ["BODY"])
if payload.get("state") != "READY" or payload.get("service") != "ULPA":
    raise SystemExit("Authenticated health response did not identify READY ULPA service")
PY
printf 'EXTERNAL_HTTPS=PASS\n'
printf 'CERTIFICATE_CHAIN_AND_HOSTNAME=PASS\n'
printf 'TLS_HANDSHAKE=PASS\n'
printf 'AUTHENTICATED_ULPA_HEALTH=PASS\n'
printf '%s\n' "$META"
