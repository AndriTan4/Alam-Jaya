#!/bin/bash
# Ambil versi terbaru dari GitHub lalu pasang ulang (data toko TIDAK hilang).
# Jalankan sebagai root dari folder hasil git clone:  bash update.sh
set -e
HERE="$(cd "$(dirname "$0")" && pwd)"
if [ -f "$HERE/server.py" ]; then SRC="$HERE"; else SRC="$(cd "$HERE/.." && pwd)"; fi
cd "$SRC"
git pull --ff-only
cp server.py /opt/toko-ayam/
if [ -d static ]; then cp -r static/. /opt/toko-ayam/static/
else for f in index.html shim.js icon.svg manifest.webmanifest; do cp "$f" /opt/toko-ayam/static/; done; fi
chown -R toko:toko /opt/toko-ayam
systemctl restart toko-ayam
echo "Update selesai."
