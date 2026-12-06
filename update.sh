#!/bin/bash
# Ambil versi terbaru dari GitHub lalu pasang ulang (data toko TIDAK hilang).
# Jalankan sebagai root dari folder hasil git clone:  bash deploy/update.sh
set -e
cd "$(dirname "$0")/.."
git pull --ff-only
cp server.py /opt/toko-ayam/
cp -r static/. /opt/toko-ayam/static/
chown -R toko:toko /opt/toko-ayam
systemctl restart toko-ayam
echo "Update selesai."
