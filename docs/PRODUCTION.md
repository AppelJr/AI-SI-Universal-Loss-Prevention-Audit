# ULPA native TLS production service

ULPA terminates TLS itself on the configured production network interface. There is no loopback HTTP proxy and no plaintext application listener.

## Network contract

```text
External provider / institution / owner client
                  |
                  | TLS 1.2 / TLS 1.3
                  | TCP 443
                  v
       ULPA native TLS listener
       configured interface :443
                  |
                  v
       authenticated ULPA API
                  |
                  v
       /var/lib/ulpa/invocations.jsonl
```

- Public URL: `https://<production-hostname>/`
- Application listener: configured network interface, TCP 443.
- TLS terminates in the ULPA Python service using the configured certificate chain and private key.
- No Nginx dependency, loopback HTTP proxy, public port 9880, or HTTP fallback.
- TCP 80 is not opened by this deployment.
- Existing developer ports 9897, 9898, and 9899 are not modified or reused.
- The OpenAI project key is not read by the ULPA HTTP service.
- Startup fails if TLS material is absent or invalid.

## Deploy

Prerequisites: Linux with systemd, Python 3.11+, OpenSSL, curl, iproute2, a public DNS A/AAAA record, a valid full-chain TLS certificate, matching private key, and an external firewall/security-group rule allowing inbound TCP 443.

```sh
sudo deploy/production/install.sh <production-hostname> <fullchain.pem> <privkey.pem> "$PWD"
```

The installer validates certificate SAN, expiry and key correspondence; installs protected TLS files; creates a dedicated unprivileged `ulpa` account; grants only `CAP_NET_BIND_SERVICE` to bind TCP 443; installs the service; and performs a certificate-verified HTTPS health check. It refuses to overwrite an existing TCP 443 listener.

The installer performs a local, certificate-verified TLS health check only after confirming that systemd is active, TCP 443 is bound to a non-loopback interface, the service runs as the unprivileged `ulpa` account, and `CAP_NET_BIND_SERVICE` is effective in the running process. It does not claim public DNS or external reachability. From a separate network, run `ULPA_PROBE_TOKEN=<token> deploy/production/verify-public.sh <production-hostname>`; this independently resolves public DNS and performs a certificate-validating TLS handshake plus authenticated health request without DNS overrides. The token must be obtained through an approved secret channel and must never be committed or logged. The installer does not create DNS, issue a certificate, or alter firewall rules. Certificate renewal must update the deployed certificate files and restart `ulpa.service`; automatic renewal is not configured by this package.

## Service operations

```sh
sudo systemctl status ulpa.service
sudo journalctl -u ulpa.service --since today
sudo ss -ltnp '( sport = :443 )'
```

The service binds to `0.0.0.0:443` by default. Set `ULPA_API_HOST` to a specific assigned interface address where required. `ULPA_ALLOWED_HOSTS` must contain production DNS name(s), comma-separated.

## Security boundary

TLS provides transport confidentiality and server authentication when clients validate the real certificate chain. The API additionally requires a bearer token. This implementation does not yet provide institutional OIDC/SAML federation, per-client mTLS identity, tenant isolation certification, FIPS-validated cryptographic module attestation, or sector-specific authorization. Those remain separate release gates for regulated deployments.

Provider adapters, authoritative billing reconciliation, and signed production SCAR remain `NOT_CONNECTED` / `NOT_RUN` until independently integrated and verified. A successful HTTPS health check proves only that the TLS listener and health endpoint work.
