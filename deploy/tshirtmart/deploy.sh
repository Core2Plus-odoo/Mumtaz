#!/usr/bin/env bash
# Create or restart the TShirt Mart instance. Safe to re-run: an existing
# database is left as it is.
#   deploy/tshirtmart/deploy.sh AE      # first run, with the country code
#   deploy/tshirtmart/deploy.sh         # afterwards
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
umask 077

die() { echo "ERROR: $*" >&2; exit 1; }
compose() { docker compose "$@"; }

if [ ! -f .env ]; then
  cp .env.example .env
  for k in POSTGRES_PASSWORD ADMIN_PASSWORD LOGIN_PASSWORD; do
    sed -i "s|^$k=.*|$k=$(openssl rand -hex 24)|" .env
  done
  echo "Created deploy/tshirtmart/.env with generated passwords."
fi
[ -n "${1:-}" ] && sed -i "s|^COUNTRY_CODE=.*|COUNTRY_CODE=${1^^}|" .env
set -a; . ./.env; set +a

[[ "$COUNTRY_CODE" =~ ^[A-Z]{2}$ ]] || die "give the country code, e.g. deploy.sh AE"
[[ "$DB_NAME" =~ ^[a-z0-9_]+$ ]] || die "DB_NAME must be lowercase letters, digits or _"
for k in POSTGRES_PASSWORD ADMIN_PASSWORD LOGIN_PASSWORD; do
  [ -n "${!k}" ] || die "$k is empty in .env"
done

sed -e "s|__ADMIN_PASSWORD__|$ADMIN_PASSWORD|" \
    -e "s|__POSTGRES_USER__|$POSTGRES_USER|" \
    -e "s|__POSTGRES_PASSWORD__|$POSTGRES_PASSWORD|" \
    -e "s|__DB_NAME__|$DB_NAME|g" odoo.conf.tmpl > odoo.rendered.conf
chmod 644 odoo.rendered.conf    # read by the container's odoo user
chmod 700 .                     # ...but not by other users on the host

compose up -d --wait db
sql() { compose exec -T db psql -U "$POSTGRES_USER" -d "$1" -tAc "$2"; }
odoo_run() { compose run --rm --no-deps -T odoo odoo "$@"; }
shell() {
  compose run --rm --no-deps -T -e COMPANY_NAME -e COUNTRY_CODE -e LOGIN_PASSWORD -e DOMAIN \
    odoo odoo shell -d "$DB_NAME" --no-http
}

# The marker is written last, so a half-finished first install is completed by
# the next run instead of being mistaken for a finished one.
done_marker=""
if [ "$(sql postgres "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'")" = "1" ]; then
  done_marker="$(sql "$DB_NAME" "SELECT value FROM ir_config_parameter WHERE key='tshirtmart.installed'" 2>/dev/null || true)"
fi

if [ "$done_marker" != "1" ]; then
  compose stop odoo >/dev/null 2>&1 || true
  odoo_run -d "$DB_NAME" -i base --stop-after-init --no-http
  # Country goes in before "account" so Odoo picks the matching localisation.
  shell <<'PY'
import os
country = env['res.country'].search([('code', '=', os.environ['COUNTRY_CODE'])], limit=1)
assert country, 'unknown country code'
company = env.ref('base.main_company')
vals = {'name': os.environ['COMPANY_NAME'], 'country_id': country.id}
if country.currency_id:
    country.currency_id.active = True
    vals['currency_id'] = country.currency_id.id
company.write(vals)
env.ref('base.user_admin').write({'password': os.environ['LOGIN_PASSWORD']})
env.cr.commit()
PY
  odoo_run -d "$DB_NAME" -i "$APPS" --stop-after-init --no-http
  shell <<'PY'
import os
p = env['ir.config_parameter'].sudo()
p.set_param('web.base.url', 'https://' + os.environ['DOMAIN'])
p.set_param('web.base.url.freeze', 'True')
p.set_param('tshirtmart.installed', '1')
env.cr.commit()
PY
  # "odoo shell" exits 0 even when the script inside fails, so check the result.
  [ "$(sql "$DB_NAME" "SELECT value FROM ir_config_parameter WHERE key='tshirtmart.installed'")" = "1" ] \
    || die "setup did not finish; see the output above. Do not expose this instance."
fi

compose up -d --wait odoo
echo "OK: http://127.0.0.1:${HTTP_PORT}  database=$DB_NAME  login=admin (password: LOGIN_PASSWORD in .env)"
