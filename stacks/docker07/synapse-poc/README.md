# Synapse test server

Throwaway `server_name` `syn-poc.ffmuc.net`, no federation, no registration, login through Keycloak realm `chat`
(client `synapse-poc`, group `matrix-poc`). One router port (8010) serves Synapse, MAS (`/auth/`) and webhooks
(`/hookshot/`); Element Web is on 8012. `/_synapse/admin` is not reachable through the router.

## Host data (`/srv/docker/synapse-poc`)

| Path | Owner | Content |
|---|---|---|
| `db/` | 70 | PostgreSQL (databases `synapse`, `mas`); dump it, do not back up the live files |
| `media/` | 10800 | uploaded files |
| `keys/signing.key` | 10800 | Synapse signing key |
| `mas-keys/rsa.pem` | 10801 | MAS signing key, also signs the Keycloak client assertion |
| `hookshot/passkey.pem` | 10810 | required by hookshot at start |

A restore needs both dumps, `media/`, the keys and the same `SYNAPSE_POC_*` secrets.
