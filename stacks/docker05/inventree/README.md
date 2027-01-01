# InvenTree

Hardware inventory: https://inventar.fnmuc.net (public, HAProxy `inventree_backend`; `inventar.ffmuc.net` redirects there), https://inventar.ov.ffmuc.net (Nebula only, Traefik).

- **Login** only by OIDC (Keycloak realm `ffmuc`, client `inventree`). Its flow refuses everyone outside the groups `inventar`
  (read) and `inventar-pflege` (edit) and asks for a second factor. The groups are copied at each login.
- **Leaving:** taking somebody out of the Keycloak group stops new logins. Open sessions and API tokens go on, so also
  deactivate the user in InvenTree.
- **Emergency account** `notfall` (`INVENTREE_ADMIN_PASSWORD`): only at `inventar.ov.ffmuc.net`. The public port of `proxy` closes the
  admin pages, password, mail and basic login (`config/Caddyfile`).
- **Rights:** `config/setup.py`. The delete button is closed for everyone but the emergency account; editors can still merge stock
  items, which removes the merged one, so keep to serial numbers.

## Data model

A device is a stock item with the serial number `FFMUC-0001` and up. An invoice is a purchase order (supplier reference = invoice
number, start date = invoice date): book devices in from it, the link cannot be set later. Lent devices are in
`Ausgeliehen/<nickname>`. NetBox leads for everything that is mounted.

## First setup (on docker05)

1. `install -d -m 700 /srv/docker/inventree; install -d /srv/docker/inventree/data/{static,media}; install -d -o 70 -g 70 -m 700 /srv/docker/inventree/postgres19`
2. Keycloak client, groups and flow; the variables in `stacks/README.md`.
3. Merge only after 1 and 2: Komodo deploys on its schedule. The first start takes about two minutes.
4. `docker exec -i inventree-server-1 sh -c 'cd src/backend/InvenTree && python3 manage.py shell' < config/setup.py`, then
   `docker restart inventree-server-1` (rights are only calculated at the start).
5. NetBox config context of docker05, `backup.dump_commands`:
   `"inventree.dump": "docker exec inventree-db-1 pg_dump -Fc -Z0 -U inventree inventree"`. Invoices and pictures are in `/srv`.

## Update and restore

An image update migrates the database at the start; there is no way back without a restore. Restore: stop `server` and `worker`, `pg_restore`
into an empty database `inventree`, put back `data/media`, start.
