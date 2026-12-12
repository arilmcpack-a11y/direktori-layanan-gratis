# Direktori Layanan Gratis

Aplikasi direktori layanan gratis dengan backend Python/SQLite, penyimpanan server persisten, usulan komunitas yang harus ditinjau, serta laporan perubahan. Data layanan nyata tidak dipraisi; layanan hanya muncul setelah pengelola memeriksa sumber dan menyetujuinya.

## Menjalankan lokal

Memerlukan Python 3.9+; tidak memerlukan paket pihak ketiga.

```sh
python3 server.py
```

Buka `http://127.0.0.1:8000`. SQLite dibuat otomatis di `data/directory.sqlite3`. Atur `DIRECTORY_DB` untuk lokasi basis data lain dan `PORT` untuk port berbeda. Gunakan penyimpanan persisten/backup volume saat deploy.

## Moderasi

Setel kunci admin sebelum menjalankan server:

```sh
DIRECTORY_ADMIN_KEY='ganti-dengan-rahasia-panjang' python3 server.py
```

Masukkan kunci itu di bagian **Moderasi pengelola** untuk meninjau antrean. Kunci hanya disimpan dalam memori halaman selama sesi. Kiriman publik masuk status `pending`, tidak ditampilkan pada direktori sebelum admin memilih setujui. Admin juga dapat menutup atau mengabaikan laporan perubahan. Tanpa `DIRECTORY_ADMIN_KEY`, fungsi admin ditutup.

## Fitur

- Pencarian nama/keterangan dan filter kategori/area.
- Form usulan dengan sumber publik, tanggal pemeriksaan, cakupan/ketentuan gratis, syarat, jam, dan kontak publik.
- Pemeriksaan admin sebelum publikasi, serta laporan warga tentang perubahan/kesalahan.
- Favorit lokal, tema terang/gelap, bahasa Indonesia/English, ekspor cadangan JSON serta pemulihan daftar favorit.
- Permintaan notifikasi browser hanya memberi notifikasi uji saat tombol ditekan; aplikasi tidak mengirim pengingat terjadwal.
- Penyimpanan SQLite persisten, validasi ukuran/kolom, batas permintaan sederhana, dan endpoint kesehatan.

## API

- `GET /api/health` — status backend/database dan apakah admin disetel.
- `GET /api/services` — daftar layanan berstatus verified.
- `POST /api/contributions` — usulan baru menjadi pending.
- `POST /api/reports` — laporan untuk layanan verified.
- Endpoint admin memakai header `X-Admin-Key`: `GET /api/admin/queue`, `POST /api/admin/decision`, `POST /api/admin/report-decision`.

## Deploy dan batasan keamanan

Server bawaan hanya bind ke `127.0.0.1` untuk pemakaian lokal. Untuk hosting, tempatkan di balik HTTPS reverse proxy, jalankan sebagai user non-root, atur kunci admin kuat sebagai secret environment, batasi akses/backups database, dan sesuaikan perlindungan spam/rate limit untuk trafik sebenarnya. Server ini belum memiliki akun pengguna, pemulihan akun, verifikasi otomatis atas klaim gratis, atau notifikasi terjadwal. Verifikasi sumber admin tidak menjamin layanan masih tersedia; pengguna perlu mengecek sumber langsung sebelum bertindak. Jangan masukkan informasi sensitif. Bukan layanan darurat.
