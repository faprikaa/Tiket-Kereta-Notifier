# Docker

Butuh Docker Engine dan Docker Compose v2 yang sudah terpasang. Image ditargetkan
untuk Linux `amd64`; host ARM memerlukan emulasi. `setup.sh` tidak diperlukan.

```bash
cp config.yml.example config.yml
# Isi config.yml: token bot, chat ID, rute, dan tanggal.

# Folder log tunnel di-bind ke container; user di dalam image ber-UID 10001.
mkdir -p logs && sudo chown 10001:10001 logs
```

Container berjalan sebagai user non-root UID/GID `10001`. Pada Linux, pastikan
file config dapat dibaca user tersebut tanpa membukanya untuk semua user:

```bash
sudo chown "$(id -u):10001" config.yml
chmod 640 config.yml

docker compose build
docker compose run --rm notifier python main.py check   # tes config dan provider
docker compose up -d
docker compose logs -f notifier
# Hentikan:
docker compose down
```

- `config.yml` wajib disiapkan sendiri; token/chat ID asli tidak disimpan di repo
  atau image. Compose memasangnya read-only dan menolak source yang belum ada
  (bukan membuat direktori `config.yml` tanpa sengaja).
- Image memasang dependency Python, library Firefox, binary Camoufox, dan
  `cloudflared` dengan SHA-256 terverifikasi. Browser diunduh saat build dengan
  user yang sama seperti runtime. Build memerlukan akses internet; tidak
  menjalankan monitoring atau mengirim pesan Telegram.
- Tidak ada port host yang dipublikasikan. Polling memakai koneksi outbound;
  jika `webhook.enabled: true`, Cloudflare Tunnel di dalam container menangani
  koneksi masuk ke webhook. Tidak perlu menambah `ports:`.
- Untuk proxy yang berjalan di host, gunakan misalnya
  `socks5://host.docker.internal:40000`, bukan `127.0.0.1`. Pada Linux bridge,
  proxy harus listen pada alamat host yang terjangkau dari container; listener
  loopback-only tidak cukup. Batasi akses dengan firewall ke jaringan Docker,
  jangan mengekspos proxy terbuka ke internet. Proxy di container lain memakai
  nama service pada network yang sama.
- Jangan jalankan dua instance dengan token bot yang sama. Pause/sleep dan
  riwayat monitoring berada di memori dan hilang saat restart.
- Setelah mengedit config, jalankan `docker compose up -d --force-recreate`.
  Pembaruan kode/dependency membutuhkan `docker compose up -d --build`.
