# ULPA production ingress

The ULPA API is an internal service, not a public HTTP listener.

## Production topology

```text
Internet / owner browser
        |
        | HTTPS :443 (TLS 1.2/1.3)
        v
Nginx TLS ingress
        |
        | HTTP over loopback only
        v
127.0.0.1:9880  ULPA API
        |
        v
/var/lib/ulpa/invocations.jsonl
```

- Public application URL: `https://<configured-public-hostname>/`
- Public ingress: TCP 443 only for application traffic.
- TCP 80: permanent redirect to HTTPS; it does not serve the application.
- Internal ULPA service: `127.0.0.1:9880`; it rejects all non-loopback bind configuration.
- Existing developer services on 9897, 9898, and 9899 are not changed or reused.
- The OpenAI project key is not read by this service and is never a bind-host setting.
- The owner bearer token is generated on the host, stored in `/etc/ulpa/ulpa.env` with root/ULPA-group permissions, and never printed by the installer.

## Install on the production host

Prerequisites: Linux with systemd, Nginx, OpenSSL, curl, Python 3.11+, a DNS record for the public hostname pointing to this host, and a valid TLS certificate whose SAN matches that hostname.

Run from a checked-out copy of this repository:

```sh
sudo deploy/production/install.sh <public-hostname> <certificate.pem> <private-key.pem> "$PWD"
```

The installer validates the certificate hostname and key pair, installs a dedicated unprivileged `ulpa` service, binds the API only to loopback port 9880, configures Nginx HTTPS ingress on 443, redirects port 80, starts both services, and performs authenticated internal and external HTTPS health checks. It fails rather than creating an HTTP public endpoint when prerequisites are missing.

The installer does not create DNS records, request certificates, alter the existing 9897–9899 services, merge branches, or claim provider/billing/SCAR certification.

## Operations

```sh
sudo systemctl status ulpa.service
sudo systemctl status nginx
sudo journalctl -u ulpa.service --since today
sudo nginx -t
```

The service does not log request headers, bearer tokens, event bodies, prompts, or completions. The ledger remains metadata-only. A successful HTTPS health check proves the public TLS route and service availability; it does not prove provider billing reconciliation or signed SCAR.

## Evidence gates

The API reports provider adapters, billing reconciliation, signed SCAR, and production certification independently. They remain `NOT_CONNECTED`, `NOT_RUN`, or `NOT_CERTIFIED` until their actual integrations pass independent verification. The existing ULPA application ledger uses its currently implemented hash-chain mechanism; it is not upgraded to BLAKE3 or ML-DSA-87 by this deployment package.
