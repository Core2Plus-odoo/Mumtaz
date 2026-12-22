# TShirt Mart - Odoo 19 Community

Isolated instance: own containers, PostgreSQL 16, filestore and passwords.
No custom addons are mounted.

| | |
|---|---|
| Domain | `tshirtmart.mumtaz.digital` |
| Database | `tshirtmart` |
| Ports | 8090 (HTTP), 8091 (websocket), loopback only |
| Secrets | `deploy/tshirtmart/.env`, generated on the server, never committed |

## Create it (on the VPS, once this is on `main`)

1. DNS (Hostinger): A record `tshirtmart` -> the VPS IP.
2. Check the ports are free (no output means free): `ss -ltn | grep -E ':809[01] '`
3. Start it, with the client's country code:

        cd /opt/mumtaz && git pull --ff-only
        deploy/tshirtmart/deploy.sh AE

4. Certificate and nginx:

        certbot certonly --nginx -d tshirtmart.mumtaz.digital
        cp deploy/tshirtmart/nginx/tshirtmart.mumtaz.digital.conf /etc/nginx/sites-enabled/
        nginx -t && systemctl reload nginx

5. Nightly backup (`crontab -e`):

        37 2 * * * /opt/mumtaz/deploy/tshirtmart/backup.sh >> /var/log/tshirtmart-backup.log 2>&1

## Change the domain
Edit `DOMAIN` in `.env` and the nginx file before the first run.

## Still to decide
Outgoing mail server, users and roles, off-server backup target.
