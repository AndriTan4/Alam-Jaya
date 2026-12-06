# Toko Ayam Potong — versi server (Biznet Gio)

Tampilan dan fiturnya sama dengan aplikasi di claude.ai: Jual, Beli, Stok, Tagihan (mingguan, bulanan, atau hari tertentu), kelompok kurang bayar, Lunas dan bukti lunas, struk gambar, edit nota, kalender, laporan, serta login pemilik dan kasir.
Bedanya, data disimpan di server Anda sendiri (file `data/toko.db`).

Kebutuhan server: hanya **Python 3** (sudah ada di Ubuntu). Tidak perlu instal library tambahan.

---

## Langkah pemasangan

### 1. Pesan VPS di Biznet Gio
Di portal Biznet Gio, buka **Compute → NEO Lite**:
- Paket: yang paling kecil sudah cukup.
- OS: **Ubuntu 24.04** (atau 22.04).
- Buat password root dan catat. Jangan dibagikan ke siapa pun.

Setelah VPS aktif, catat **IP publik**-nya.

### 2. Simpan kode di GitHub
1. Buat repository baru di github.com, misalnya `toko-ayam`.
2. Klik **Add file → Upload files**, lalu seret **semua isi** folder ini (`server.py`, `static/`, `deploy/`, `README.md`, `.gitignore`).
3. Klik **Commit changes**.

> Kode ini tidak berisi password atau data toko, jadi repository boleh **Public**. Kalau dibuat **Private**, saat `git clone` Anda perlu login dengan token GitHub.

### 3. Masuk ke VPS
Pilih salah satu:
- **Dari portal Biznet Gio**: buka detail VPS, lalu cari tombol **Console**.
- **Dari laptop Windows**: buka PowerShell, lalu ketik `ssh root@IP_SERVER`.
- **Dari HP Android**: pakai aplikasi *Termius*, lalu tambahkan host dengan IP server, user `root`, dan password Anda.

### 4. Pasang aplikasi (satu perintah)
```bash
git clone https://github.com/USERNAME/toko-ayam.git
cd toko-ayam
bash deploy/install.sh
```
Tunggu sekitar 2–5 menit sampai muncul **SELESAI**. Setelah itu buka `http://IP_SERVER` di HP dan buat **akun pemilik**.

> Lakukan langkah ini **segera setelah** pemasangan selesai, supaya orang lain tidak lebih dulu membuat akun pemilik.

### 5. Pindahkan data dari aplikasi claude.ai
1. Di aplikasi claude.ai, buka **Lainnya → Pengaturan toko & backup → Download backup**. Anda akan mendapat file `.json`.
2. Di aplikasi server, buka **Lainnya → Pengaturan toko & backup → Pulihkan / pindahkan data**, lalu pilih file tadi.

Semua barang, customer, nota, pembayaran, dan pengaturan toko ikut pindah.

### 6. Pasang domain + HTTPS (gembok)
1. Beli domain, misalnya `namatoko.my.id`, lewat menu **Domain** di portal Biznet Gio atau penyedia lain.
2. Di pengaturan DNS domain, buat dua **A record**: `@` dan `www`, keduanya diarahkan ke **IP_SERVER**.
3. Tunggu 5–30 menit, lalu di VPS jalankan:
```bash
cd toko-ayam
bash deploy/install.sh namatoko.my.id
```
Setelah itu aplikasi bisa dibuka di `https://namatoko.my.id`.

> Selama belum ada domain, aplikasi berjalan lewat `http://IP` tanpa gembok. Pakai sementara saja, dan segera pasang domain.

### 7. Pasang di layar HP
Buka alamatnya di Chrome HP, ketuk menu ⋮, lalu pilih **Tambahkan ke layar utama**.

---

## Sehari-hari

| Keperluan | Caranya |
|---|---|
| Tambah kasir | Aplikasi → **Lainnya → Pengguna & kasir** |
| Backup otomatis | Berjalan setiap malam jam 23:30 di server (`/var/backups/toko-ayam/`, disimpan 60 hari) |
| Backup manual | **Lainnya → Pengaturan → Download backup**. Simpan di Google Drive seminggu sekali. |
| Update aplikasi | Unggah file baru ke GitHub, lalu di VPS: `cd toko-ayam && bash deploy/update.sh` |
| Cek aplikasi jalan | `systemctl status toko-ayam` |
| Restart aplikasi | `systemctl restart toko-ayam` |

## Kalau ada masalah
- **Halaman tidak bisa dibuka lewat IP**: di portal Biznet Gio, cek apakah ada pengaturan *firewall/security group* untuk VPS. Kalau ada, buka port **80** dan **443**.
- **HTTPS gagal**: biasanya domain belum mengarah ke IP server. Tunggu beberapa menit, lalu jalankan ulang perintah di langkah 6.
- **Lupa password pemilik**: minta pemilik lain mereset lewat menu Pengguna. Kalau tidak ada pemilik lain, hubungi orang yang memasang server.
