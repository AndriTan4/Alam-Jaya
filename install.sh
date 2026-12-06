#!/bin/bash
# =====================================================================
#  Pasang Aplikasi Toko Ayam Potong di VPS Ubuntu (mis. Biznet Gio NEO Lite)
#
#  Cara pakai (sebagai root, dari folder hasil git clone):
#     bash deploy/install.sh                 -> pakai IP dulu (http)
#     bash deploy/install.sh namatoko.my.id  -> pakai domain + https
#
#  Aman dijalankan ulang (mis. setelah domain siap).
# =====================================================================
set -e
DOMAIN="${1:-}"
HERE="$(cd "$(dirname "$0")" && pwd)"
# file boleh berada dalam satu folder (tanpa subfolder static/deploy) atau tersusun rapi
if [ -f "$HERE/server.py" ]; then SRC="$HERE"; else SRC="$(cd "$HERE/.." && pwd)"; fi
APP=/opt/toko-ayam

if [ "$(id -u)" != "0" ]; then echo "Jalankan sebagai root (sudo -i dulu)"; exit 1; fi

echo "==> 1/6 Memasang paket yang dibutuhkan..."
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y python3 nginx sqlite3 certbot python3-certbot-nginx git
timedatectl set-timezone Asia/Jakarta || true

echo "==> 2/6 Menyalin aplikasi ke $APP ..."
id toko >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin toko
mkdir -p "$APP/data" "$APP/static" /var/backups/toko-ayam
cp "$SRC/server.py" "$APP/"
if [ -d "$SRC/static" ]; then cp -r "$SRC/static/." "$APP/static/"
else for f in index.html shim.js icon.svg manifest.webmanifest; do cp "$SRC/$f" "$APP/static/"; done; fi
chown -R toko:toko "$APP" /var/backups/toko-ayam
chmod 700 "$APP/data"

SECURE=0
[ -n "$DOMAIN" ] && SECURE=1

echo "==> 3/6 Menjalankan aplikasi sebagai layanan (otomatis hidup 24 jam)..."
cat > /etc/systemd/system/toko-ayam.service <<EOF
[Unit]
Description=Aplikasi Toko Ayam Potong
After=network.target

[Service]
User=toko
WorkingDirectory=$APP
Environment=PORT=8000
Environment=HOST=127.0.0.1
Environment=COOKIE_SECURE=$SECURE
Environment=TZ=Asia/Jakarta
Environment=QUIET=1
ExecStart=/usr/bin/python3 $APP/server.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable toko-ayam >/dev/null
systemctl restart toko-ayam

echo "==> 4/6 Mengatur nginx..."
cat > /etc/nginx/sites-available/toko-ayam <<EOF
server {
    listen 80 default_server;
    server_name ${DOMAIN:-_} ${DOMAIN:+www.$DOMAIN};
    client_max_body_size 60m;
    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
EOF
ln -sf /etc/nginx/sites-available/toko-ayam /etc/nginx/sites-enabled/toko-ayam
rm -f /etc/nginx/sites-enabled/default
nginx -t && systemctl reload nginx

echo "==> 5/6 Backup otomatis tiap malam jam 23:30 (disimpan 60 hari)..."
cat > /etc/cron.d/toko-ayam-backup <<EOF
30 23 * * * toko sqlite3 $APP/data/toko.db ".backup '/var/backups/toko-ayam/toko-\$(date +\%F).db'" && find /var/backups/toko-ayam -name 'toko-*.db' -mtime +60 -delete
EOF

if [ -n "$DOMAIN" ]; then
  echo "==> 6/6 Memasang HTTPS (gembok) untuk $DOMAIN ..."
  WWW=""
  if getent hosts "www.$DOMAIN" >/dev/null; then WWW="-d www.$DOMAIN"; fi
  certbot --nginx -d "$DOMAIN" $WWW --non-interactive --agree-tos --register-unsafely-without-email --redirect \
    || echo "!! HTTPS gagal. Pastikan domain sudah diarahkan ke IP server ini, tunggu beberapa menit, lalu jalankan ulang."
  echo
  echo "SELESAI. Buka:  https://$DOMAIN"
else
  IP=$(curl -s -4 ifconfig.me || hostname -I | awk '{print $1}')
  echo "==> 6/6 HTTPS dilewati (belum ada domain)."
  echo
  echo "SELESAI. Buka:  http://$IP"
  echo "Setelah domain siap, jalankan lagi perintah ini dengan nama domain di belakangnya."
fi
echo "Status aplikasi:  systemctl status toko-ayam"
