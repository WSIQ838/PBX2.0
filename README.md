# PBX2.0

Original self-hosted Linux PBX project. Milestone 0.2 provides a management service, Asterisk PJSIP extensions, parallel ring groups, and static SIP peer routing. It is a development foundation, not a production-ready replacement for an existing PBX.

## Start a disposable Linux Docker lab

Install Docker Engine and Docker Compose v2. Clone this repository, then:

```sh
cp .env.example .env
chmod 600 .env
# Edit .env: set a unique ADMIN_PASSWORD (at least 20 characters).
# Set SIP_BIND to the lab host's LAN IP only if you want LAN phones to connect.
docker compose up --build -d
docker compose ps
```

Open http://127.0.0.1:8095 on the Docker host (username admin, password from .env). From another computer, use an SSH tunnel:
```sh
ssh -L 8095:127.0.0.1:8095 user@lab-host
```

Create two extensions, save each generated SIP password securely, click Publish configuration, and apply it during a maintenance window:
```sh
docker compose restart asterisk
docker compose exec asterisk asterisk -rx 'pjsip show endpoints'
docker compose exec asterisk asterisk -rx 'pjsip show contacts'
```
Register two SIP softphones to the lab host's configured SIP_BIND address on UDP 5060 with their extension numbers and passwords. Dial the other extension. Real calls require a host with working Docker and SIP clients; they have not been tested in this project yet.

Asterisk uses Linux host networking for RTP. The default SIP bind is loopback. Before setting a LAN IP, configure the host firewall to allow UDP 5060 and UDP 10000–10100 **only from trusted LAN devices**. Do not expose SIP or RTP to the internet. Keep this lab separate from an existing PBX; ports may conflict. External dialing is disabled by default. Static IP-authenticated SIP peers can be configured for a lab; no registration-based trunks or emergency calling are supported. Do not use this development PBX for actual emergency or critical calls. Management is HTTP Basic over loopback only; do not expose externally without TLS and a security review.

## Call routing (milestone 0.2)

Open **Call routing** in the management interface. Add two extensions first. Then add a ring group with a unique internal number, member extensions, and timeout. Create a static SIP peer using an exact trusted IPv4 address and UDP port. Each peer is mapped to its own inbound context. Add an exact DID and target extension or ring group. Unknown DIDs have no route.

An outbound rule requires a digit prefix, total dialed length, number of leading digits to strip, and an explicit list of allowed extensions. For example, prefix 9, length 11, strip 1 passes ten digits to a configured test peer. No rules are present by default; a trunk does not grant dialing privileges. Route patterns are checked for conflicts, and referenced extensions cannot be deleted. The management page saves edits separately from publication and rejects stale edits.

Static IP authentication requires matching peer-side configuration and firewall rules. This release does not register to providers, manage SIP credentials for trunk authentication, configure NAT, provide TLS/SRTP or support emergency dialing. Only use trusted lab peers; the code has not been exercised against an actual SIP provider. Publish configuration, restart Asterisk, and verify its endpoint and dialplan output before calling.

## Architecture

- Python standard library HTTP service, SQLite, original responsive admin UI.
- Asterisk 20 package from Ubuntu 24.04; separate management and PBX containers.
- Named config and state volumes; no Docker socket, privileged containers, or host configuration writes.
- Explicit, atomic configuration publication; Asterisk reads the published revision with a read-only mount. Restarting Asterisk interrupts calls.
- SIP secrets are machine-generated and shown once. They must be recoverable from the protected database for PJSIP configuration; protect backups and volumes. No secret is committed to Git.
- Application data persists across normal container recreation. Do not run `docker compose down -v` unless intentionally deleting the lab.

## Development tests

```sh
python3 -m unittest discover -s tests -v
```

## Roadmap

1. Internal calling foundation and registration verification.
2. Static SIP peers, basic inbound and restricted outbound routes, ring groups (implemented in code); provider authentication, caller ID policies and runtime verification remain.
3. IVR, time conditions, voicemail, ring groups and queues.
4. Provisioning, CDRs, recording, backup/restore, monitoring, TLS/SRTP and access control.
5. Multi-tenant isolation, WebRTC clients, user portal, mobile apps.
6. AI agents, local transcription, integrations and management API.

No third-party proprietary code, assets, license bypasses, or copied interfaces are included. Project licensing is to be decided by the repository owner; dependencies retain their own licenses.
