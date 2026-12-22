#!/usr/bin/env bash
#
# TShirt Mart: its own Odoo 19 Community instance.
#
#   sudo TSM_COUNTRY=PK bash deploy/tshirtmart/install.sh
#
# TSM_COUNTRY (two letters: PK, AE, SA, ...) is required on the first run. It
# decides the currency and the chart of accounts, and those cannot be swapped
# once entries are posted, so the script asks instead of guessing.
#
# Shares nothing with the other tenants on the server except PostgreSQL and
# nginx themselves: own OS user, database, database role, Odoo source, ports,
# service, log and vhost (docs/infrastructure-audit/11_TARGET_ARCHITECTURE.md).
#
# Safe to re-run: finished steps are detected and skipped, and passwords, data
# and the Odoo version are left alone. If DNS is not ready, Odoo is installed
# on loopback only; re-run once the A record exists to add nginx and HTTPS.
# The login page is never served over plain HTTP.

set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd /

NAME=tshirtmart
COMPANY="${TSM_COMPANY:-TShirt Mart}"
COUNTRY="$(printf '%s' "${TSM_COUNTRY:-}" | tr '[:lower:]' '[:upper:]')"
DOMAIN="${TSM_DOMAIN:-tshirtmart.mumtaz.digital}"
MODULES="${TSM_MODULES:-contacts,crm,sale_management,purchase,stock,account}"
HTTP_PORT="${TSM_HTTP_PORT:-8081}"
GEVENT_PORT="${TSM_GEVENT_PORT:-8082}"
CERTBOT_EMAIL="${CERTBOT_EMAIL:-}"
ODOO_VERSION=19.0

OS_USER="odoo-$NAME"
DB="${NAME}_prod"
ROLE="$NAME"
BASE="/opt/odoo/$NAME"
CONF="/etc/odoo/$NAME.conf"
LOG_DIR="/var/log/odoo-$NAME"
SERVICE="odoo-$NAME"
SECRETS="/root/$NAME-credentials.txt"
VHOST="/etc/nginx/sites-available/$DOMAIN.conf"
VHOST_LINK="/etc/nginx/sites-enabled/$DOMAIN.conf"
ACME_ROOT="/var/www/acme-$NAME"

log()  { printf '\n\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;31m!!\033[0m %s\n' "$*" >&2; }
die()  { warn "$*"; exit 1; }

as_odoo() { sudo -u "$OS_USER" -H "$@"; }
pg()      { sudo -u postgres psql -v ON_ERROR_STOP=1 -tAq "$@"; }
odoo()    { as_odoo "$BASE/venv/bin/python3" "$BASE/odoo/odoo-bin" "$@"; }

# Run Odoo with its output captured; show the tail only if it fails.
run_odoo() {
  local out="$LOG_DIR/install.log"
  if ! odoo "$@" >>"$out" 2>&1; then
    tail -40 "$out" >&2
    die "Odoo failed. Full output: $out"
  fi
}

# ── 0. Preflight ────────────────────────────────────────────────────────────
[[ $EUID -eq 0 ]] || die "Run with sudo."
[[ -f "$HERE/backup.sh" ]] || die "backup.sh must sit next to install.sh."
[[ "$DOMAIN" =~ ^[a-z0-9.-]+$ ]] || die "Bad domain: $DOMAIN"
[[ "$MODULES" =~ ^[a-z0-9_,]+$ ]] || die "Bad module list: $MODULES"

INITIALISED=0
if command -v psql >/dev/null && id postgres >/dev/null 2>&1 \
   && [[ "$(pg -c "SELECT 1 FROM pg_database WHERE datname='$DB'")" == 1 ]] \
   && [[ "$(pg -d "$DB" -c "SELECT to_regclass('ir_module_module') IS NOT NULL")" == t ]]; then
  INITIALISED=1
fi

if [[ "$INITIALISED" == 0 && ! "$COUNTRY" =~ ^[A-Z]{2}$ ]]; then
  die "Set the company's country, e.g.: sudo TSM_COUNTRY=PK bash $0"
fi

# Another process on our ports means the other tenant wins and we stop.
if [[ ! -f "$CONF" ]]; then
  for port in "$HTTP_PORT" "$GEVENT_PORT"; do
    if [[ -n "$(ss -Hltn "sport = :$port")" ]]; then
      die "Port $port is in use. Choose others with TSM_HTTP_PORT / TSM_GEVENT_PORT."
    fi
  done
  free_mb="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)"
  disk_mb="$(df -Pm /opt | awk 'NR==2 {print $4}')"
  (( disk_mb >= 6000 )) || die "Only ${disk_mb} MB free under /opt; 6000 MB needed."
  (( free_mb >= 1500 )) || die "Only ${free_mb} MB memory available; this could starve the other Odoo services."
else
  # The ports in the existing config are the truth on a re-run.
  HTTP_PORT="$(awk -F' *= *' '$1=="http_port" {print $2}' "$CONF")"
  GEVENT_PORT="$(awk -F' *= *' '$1=="gevent_port" {print $2}' "$CONF")"
fi

# ── 1. Packages ─────────────────────────────────────────────────────────────
log "System packages"
PKGS=(git python3-venv python3-dev build-essential libpq-dev libldap2-dev
      libsasl2-dev libxml2-dev libxslt1-dev libjpeg-dev zlib1g-dev
      nginx postgresql postgresql-client curl openssl dnsutils cron logrotate)
missing=()
for p in "${PKGS[@]}"; do
  dpkg -s "$p" >/dev/null 2>&1 || missing+=("$p")
done
if (( ${#missing[@]} )); then
  apt-get update -qq
  # --no-upgrade: never move a package the other tenants already run on.
  DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-upgrade "${missing[@]}" >/dev/null
fi
command -v wkhtmltopdf >/dev/null || warn "wkhtmltopdf is missing: PDF invoices will not render until it is installed."

# ── 2. OS user and folders ──────────────────────────────────────────────────
log "User $OS_USER and $BASE"
mkdir -p /opt/odoo /etc/odoo
id -u "$OS_USER" >/dev/null 2>&1 || useradd --system --user-group --home-dir "$BASE" --shell /usr/sbin/nologin "$OS_USER"
install -d -o "$OS_USER" -g "$OS_USER" -m 750 "$BASE" "$BASE/data" "$BASE/addons" "$LOG_DIR"

# ── 3. Database ─────────────────────────────────────────────────────────────
log "Database $DB"
umask 077
touch "$SECRETS"
secret() {  # secret NAME: print the stored value, creating it if absent
  grep -q "^$1=" "$SECRETS" || echo "$1=$(openssl rand -hex 20)" >>"$SECRETS"
  sed -n "s/^$1=//p" "$SECRETS"
}
DB_PASSWORD="$(secret DB_PASSWORD)"
MASTER_PASSWORD="$(secret ODOO_MASTER_PASSWORD)"
ADMIN_PASSWORD="$(secret ODOO_ADMIN_PASSWORD)"
umask 022

[[ "$(pg -c "SELECT 1 FROM pg_roles WHERE rolname='$ROLE'")" == 1 ]] \
  || pg -c "CREATE ROLE $ROLE LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE"
pg <<<"ALTER ROLE $ROLE PASSWORD '$DB_PASSWORD'"
if [[ "$(pg -c "SELECT 1 FROM pg_database WHERE datname='$DB'")" != 1 ]]; then
  sudo -u postgres createdb --owner="$ROLE" --encoding=UTF8 --template=template0 "$DB"
fi
# By default every role on the server may connect to every database.
pg -c "REVOKE CONNECT ON DATABASE $DB FROM PUBLIC"

# ── 4. Odoo source and virtualenv ───────────────────────────────────────────
if [[ ! -d "$BASE/odoo/.git" ]]; then
  log "Downloading Odoo $ODOO_VERSION Community (a few minutes)"
  as_odoo rm -rf "$BASE/odoo.partial"
  as_odoo git clone --quiet --depth 1 --branch "$ODOO_VERSION" \
    https://github.com/odoo/odoo.git "$BASE/odoo.partial"
  as_odoo mv "$BASE/odoo.partial" "$BASE/odoo"
fi
log "Python dependencies"
[[ -x "$BASE/venv/bin/pip" ]] || as_odoo /usr/bin/python3 -m venv "$BASE/venv"
as_odoo "$BASE/venv/bin/pip" install --quiet --disable-pip-version-check \
  -r "$BASE/odoo/requirements.txt" phonenumbers

# ── 5. Configuration ────────────────────────────────────────────────────────
if [[ ! -f "$CONF" ]]; then
  log "Writing $CONF"
  install -o root -g "$OS_USER" -m 640 /dev/null "$CONF"
  cat >"$CONF" <<EOF
[options]
admin_passwd = $MASTER_PASSWORD
db_host = localhost
db_port = 5432
db_user = $ROLE
db_password = $DB_PASSWORD
db_name = $DB
dbfilter = ^$DB\$
list_db = False
db_maxconn = 16
addons_path = $BASE/odoo/addons,$BASE/addons
data_dir = $BASE/data
http_interface = 127.0.0.1
http_port = $HTTP_PORT
gevent_port = $GEVENT_PORT
proxy_mode = True
workers = 2
max_cron_threads = 1
limit_time_cpu = 120
limit_time_real = 240
logfile = $LOG_DIR/odoo.log
EOF
fi

cat >"/etc/logrotate.d/$SERVICE" <<EOF
$LOG_DIR/*.log {
    su $OS_USER $OS_USER
    weekly
    rotate 8
    compress
    delaycompress
    missingok
    notifempty
}
EOF

# ── 6. Service ──────────────────────────────────────────────────────────────
cat >"/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Odoo 19 Community - $COMPANY
After=network.target postgresql.service

[Service]
Type=simple
User=$OS_USER
Group=$OS_USER
ExecStart=$BASE/venv/bin/python3 $BASE/odoo/odoo-bin -c $CONF
Restart=always
RestartSec=5
KillMode=mixed
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=strict
ReadWritePaths=$BASE/data $LOG_DIR

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable "$SERVICE" >/dev/null 2>&1

# ── 7. Initialise the company, then the apps ────────────────────────────────
SETUP_DONE="$BASE/.setup-done"
if [[ ! -f "$SETUP_DONE" ]]; then
  [[ "$COUNTRY" =~ ^[A-Z]{2}$ ]] || die "The first run did not finish. Set TSM_COUNTRY again and re-run."
  systemctl stop "$SERVICE" 2>/dev/null || true

  log "Initialising the database"
  run_odoo -c "$CONF" --logfile= -d "$DB" -i base --stop-after-init

  # Country goes in before Accounting: that is what selects the chart of
  # accounts. The admin password goes in before the service ever starts, so
  # admin/admin never answers on the network.
  log "Company $COMPANY ($COUNTRY)"
  # The password travels on stdin, never on a command line.
  setup_script() {
    printf '%s\0%s\0%s' "$COMPANY" "$COUNTRY" "$ADMIN_PASSWORD" \
      | /usr/bin/python3 -c 'import sys; print("NAME, COUNTRY, PASSWORD =", tuple(sys.stdin.read().split("\0")))'
    cat <<'PY'
country = env['res.country'].search([('code', '=', COUNTRY)], limit=1)
assert country, 'Unknown country code %s' % COUNTRY
company = env.ref('base.main_company')
country.currency_id.active = True
company.write({'name': NAME, 'country_id': country.id, 'currency_id': country.currency_id.id})
env.ref('base.user_admin').password = PASSWORD
env.cr.commit()
print('SETUP-OK')
PY
  }
  result="$(setup_script | odoo shell -c "$CONF" --logfile= -d "$DB" --no-http 2>&1)" || true
  if ! grep -q SETUP-OK <<<"$result"; then
    tail -40 <<<"$result" >&2
    die "Company setup failed."
  fi

  log "Installing apps: $MODULES"
  run_odoo -c "$CONF" --logfile= -d "$DB" -i "$MODULES" --stop-after-init

  # Odoo only logs a warning for a module name it does not know.
  for m in ${MODULES//,/ }; do
    [[ "$(pg -d "$DB" -c "SELECT state FROM ir_module_module WHERE name='$m'")" == installed ]] \
      || die "Module $m did not install. See $LOG_DIR/install.log"
  done
  touch "$SETUP_DONE"
fi

systemctl restart "$SERVICE"
log "Waiting for Odoo on 127.0.0.1:$HTTP_PORT"
healthy=0
for _ in $(seq 1 45); do
  if curl -fsS -o /dev/null "http://127.0.0.1:$HTTP_PORT/web/login" 2>/dev/null; then healthy=1; break; fi
  sleep 2
done
(( healthy )) || die "Odoo did not answer. Check: journalctl -u $SERVICE -n 50; $LOG_DIR/odoo.log"

# ── 8. Nightly backup ───────────────────────────────────────────────────────
install -m 750 "$HERE/backup.sh" "/usr/local/sbin/$NAME-backup"
echo "37 1 * * * root /usr/local/sbin/$NAME-backup >>/var/log/$NAME-backup.log 2>&1" >"/etc/cron.d/$NAME-backup"
chmod 644 "/etc/cron.d/$NAME-backup"

# ── 9. nginx and HTTPS ──────────────────────────────────────────────────────
finish() {
  cat <<TXT

  Service      systemctl status $SERVICE
  Logs         $LOG_DIR/odoo.log
  Login        user: admin   password: ODOO_ADMIN_PASSWORD in $SECRETS
  Backups      nightly 01:37 to /var/backups/$NAME (same disk; copy them off the server)

TXT
}

SERVER_IP="$(curl -4fsS --max-time 10 https://api.ipify.org 2>/dev/null || hostname -I | awk '{print $1}')"
DOMAIN_IP="$(dig +short A "$DOMAIN" | tail -1)"
if [[ "$DOMAIN_IP" != "$SERVER_IP" ]]; then
  warn "Odoo is running, but $DOMAIN points to '${DOMAIN_IP:-nothing}', not this server ($SERVER_IP)."
  warn "Add this DNS record, wait for it to resolve, then run this script again:"
  echo "    A   $DOMAIN   $SERVER_IP"
  finish
  exit 0
fi

# grep exits non-zero when a glob matches nothing, even if it found a hit.
owners="$(grep -lsE "server_name[^;]*[[:space:]]${DOMAIN//./\\.}([[:space:];]|$)" \
  /etc/nginx/sites-enabled/* /etc/nginx/conf.d/* || true)"
owners="$(grep -vxF "$VHOST_LINK" <<<"$owners" || true)"
[[ -z "$owners" ]] || die "$DOMAIN is already served by $owners; not overriding it."

# Record how every other site answers, to prove afterwards nothing changed.
probe_sites() {
  local n
  { grep -hsoP '^\s*server_name\s+\K[^;]+' /etc/nginx/sites-enabled/* /etc/nginx/conf.d/* || true; } \
    | tr -s ' \t' '\n' | grep -E '^[a-z0-9.-]+$' | grep -vxF "$DOMAIN" | sort -u \
    | while read -r n; do
        printf '%s %s %s\n' "$n" \
          "$(curl -s  -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$n:80:127.0.0.1"  "http://$n/"  </dev/null || true)" \
          "$(curl -ks -o /dev/null -w '%{http_code}' --max-time 10 --resolve "$n:443:127.0.0.1" "https://$n/" </dev/null || true)"
      done || true
}

# Put a new vhost live, or restore the previous one if nginx rejects it.
apply_vhost() {
  local old="" err
  [[ -f "$VHOST" ]] && old="$(cat "$VHOST")"
  cat >"$VHOST"
  ln -sfn "$VHOST" "$VHOST_LINK"
  if ! err="$(nginx -t 2>&1)"; then
    if [[ -n "$old" ]]; then printf '%s\n' "$old" >"$VHOST"; else rm -f "$VHOST_LINK" "$VHOST"; fi
    echo "$err" >&2
    die "nginx rejected the configuration; it was rolled back and nginx was not reloaded."
  fi
  systemctl reload nginx
}

# nginx refuses to start on an IPv6 listen when the host has IPv6 disabled.
listen6() { [[ ! -e /proc/net/if_inet6 ]] || echo "    listen [::]:$1;"; }

http_block() {
  cat <<EOF
server {
    listen 80;
$(listen6 80)
    server_name $DOMAIN;
    location /.well-known/acme-challenge/ { root $ACME_ROOT; }
    location / { return 301 https://\$host\$request_uri; }
}
EOF
}

log "nginx for $DOMAIN"
nginx -t 2>/dev/null || die "The existing nginx configuration is already broken; fix that first (nginx -t)."
before="$(probe_sites)"
mkdir -p "$ACME_ROOT"

CERT="/etc/letsencrypt/live/$DOMAIN"
if [[ ! -f "$CERT/fullchain.pem" ]]; then
  command -v certbot >/dev/null || DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-upgrade certbot >/dev/null
  http_block | apply_vhost
  # A reload returns before the new config is serving. Wait for it: a failed
  # challenge counts against the Let's Encrypt rate limit.
  mkdir -p "$ACME_ROOT/.well-known/acme-challenge"
  echo ready >"$ACME_ROOT/.well-known/acme-challenge/preflight"
  served=""
  for _ in $(seq 1 15); do
    served="$(curl -s --max-time 5 --resolve "$DOMAIN:80:127.0.0.1" "http://$DOMAIN/.well-known/acme-challenge/preflight" || true)"
    [[ "$served" == ready ]] && break
    sleep 1
  done
  [[ "$served" == ready ]] || die "nginx is not serving the certificate challenge for $DOMAIN; not calling Let's Encrypt."
  mail=(--register-unsafely-without-email)
  [[ -n "$CERTBOT_EMAIL" ]] && mail=(-m "$CERTBOT_EMAIL")
  certbot certonly --webroot -w "$ACME_ROOT" -d "$DOMAIN" --non-interactive --agree-tos \
    --deploy-hook "systemctl reload nginx" "${mail[@]}" \
    || die "No certificate issued. Odoo stays on loopback. Fix the cause above, then re-run."
fi

{
  cat <<EOF
# Written by deploy/tshirtmart/install.sh; a re-run overwrites hand edits.
map \$http_upgrade \$${NAME}_connection_upgrade { default upgrade; '' close; }
upstream ${NAME}_odoo   { server 127.0.0.1:$HTTP_PORT; }
upstream ${NAME}_gevent { server 127.0.0.1:$GEVENT_PORT; }

EOF
  http_block
  cat <<EOF

server {
    listen 443 ssl;
$(listen6 '443 ssl')
    server_name $DOMAIN;
    ssl_certificate     $CERT/fullchain.pem;
    ssl_certificate_key $CERT/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;

    access_log /var/log/nginx/$NAME.access.log;
    error_log  /var/log/nginx/$NAME.error.log;

    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Content-Type-Options nosniff always;

    client_max_body_size 50M;
    proxy_read_timeout 720s;
    proxy_set_header Host              \$host;
    proxy_set_header X-Forwarded-Host  \$host;
    proxy_set_header X-Real-IP         \$remote_addr;
    proxy_set_header X-Forwarded-For   \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto \$scheme;
    proxy_http_version 1.1;
    proxy_set_header Upgrade           \$http_upgrade;
    proxy_set_header Connection        \$${NAME}_connection_upgrade;

    location ^~ /web/database { deny all; }
    location /websocket { proxy_pass http://${NAME}_gevent; }
    location / { proxy_pass http://${NAME}_odoo; proxy_redirect off; }

    gzip on;
    gzip_types text/css text/plain application/javascript application/json image/svg+xml;
}
EOF
} | apply_vhost
sleep 1

# Links in emails and invoices use this address. Frozen, because otherwise
# Odoo rewrites it to whatever host an administrator last logged in through.
pg -d "$DB" <<SQL
INSERT INTO ir_config_parameter (key, value) VALUES
  ('web.base.url', 'https://$DOMAIN'), ('web.base.url.freeze', 'True')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value;
SQL
systemctl restart "$SERVICE"

log "Checking https://$DOMAIN and the other sites"
code=000
for _ in $(seq 1 30); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "https://$DOMAIN/web/login" || true)"
  [[ "$code" == 200 ]] && break
  sleep 2
done

after="$(probe_sites)"
if [[ "$before" != "$after" ]]; then
  warn "Another site answers differently than before (left: before, right: after):"
  diff -y <(echo "$before") <(echo "$after") >&2 || true
  warn "To take TShirt Mart out:  rm $VHOST_LINK && nginx -t && systemctl reload nginx"
  exit 1
fi
[[ "$code" == 200 ]] || die "https://$DOMAIN/web/login answered $code. See /var/log/nginx/$NAME.error.log"

log "TShirt Mart is live: https://$DOMAIN"
finish
