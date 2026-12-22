# tshirtmart.mumtaz.digital

TShirt Mart: its own Odoo 19 Community instance, separate from every other tenant.

| | |
|---|---|
| **Status** | **Not deployed yet.** Installer written and rehearsed 22 Dec 2026; never run on the VPS |
| **Code** | Standard Odoo 19 Community, no custom modules. Installer: [`deploy/tshirtmart/`](../../deploy/tshirtmart/) |
| **Apps** | Contacts, CRM, Sales, Purchase, Inventory, Invoicing (change with `TSM_MODULES`) |
| **Database** | `tshirtmart_prod` (PostgreSQL, its own login `tshirtmart`) |
| **Service** | `odoo-tshirtmart`, own OS user, `127.0.0.1:8081` (websocket `8082`) |
| **Files** | `/opt/odoo/tshirtmart` (source, virtualenv, data, `addons/` for future modules), `/etc/odoo/tshirtmart.conf`, `/var/log/odoo-tshirtmart/` |
| **Credentials** | `/root/tshirtmart-credentials.txt` on the server (root only) |
| **Backup** | Nightly 01:37, database and filestore, 14 days, `/var/backups/tshirtmart`. **Same disk: no off-site copy yet** |

## Install

1. In Hostinger DNS add an `A` record: `tshirtmart` → `187.77.128.199`.
2. On the server (`PK` is an example: use the company's real country, because it fixes the currency and chart of accounts):

   ```bash
   sudo TSM_COUNTRY=PK bash /opt/mumtaz/deploy/tshirtmart/install.sh
   ```

3. Check that a backup can be restored:

   ```bash
   sudo tshirtmart-backup && sudo tshirtmart-backup --restore-test
   ```

If DNS is not ready, step 2 still installs Odoo on loopback; run it again later to add HTTPS. Re-running is safe.

Options, all environment variables: `TSM_DOMAIN`, `TSM_COMPANY`, `TSM_MODULES`, `TSM_HTTP_PORT`, `TSM_GEVENT_PORT`, `CERTBOT_EMAIL`.
