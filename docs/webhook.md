# Webhook lewat Cloudflare Tunnel

Biasanya tidak perlu. Bawaannya bot memakai polling, yang jalan di mana saja tanpa
membuka port. Webhook membuat perintah bot dibalas sedikit lebih cepat; kecepatan
notifikasi kursi tidak berubah.

```bash
./setup.sh --webhook
```

Lalu di `config.yml`:

```yaml
telegram:
  bot_token: "YOUR_BOT_TOKEN"
  chat_id: "YOUR_CHAT_ID"
webhook:
  enabled: true
  port: 8080
trains:
  - {name: any, origin: GMR, destination: BD, date: "2027-01-31", providers: [tickethub]}
```

Setting cloudflared dibaca dari
`cloudflared.yml` di root project (bukan `~/.cloudflared/config.yml`), jadi
loglevel/protocol/retry bisa diubah tanpa menyentuh kode.

```bash
CLOUDFLARED_CONFIG=/path/lain.yml    # override file config
CLOUDFLARED_LOG_DIR=/path/logs       # override folder log (default: ./logs)
CLOUDFLARED_READY_TIMEOUT=60         # detik nunggu tunnel bisa diakses publik
```

## Health check & fallback

Hostname quick tunnel baru bisa di-resolve beberapa saat setelah cloudflared
konek ke edge (banner cloudflared sendiri bilang "it may take some time to be
reachable"). Sebelum itu, hostname NXDOMAIN di mana-mana, termasuk dari server
Telegram. Karena itu:

1. Bot probe `<url>/health` maksimal 60s (`CLOUDFLARED_READY_TIMEOUT`). Probe
   ini cuma indikator — gagalnya tidak membatalkan apa pun.
2. `setWebhook` di-retry sampai ~5 menit (0/15/30/60/60/60/60 detik). Resolver
   Telegram yang jadi penentu, bukan probe lokal.
3. Kalau webhook tetap gagal, bot **fallback ke long-polling** supaya command
   tetap jalan tanpa jalur inbound. Statusnya dikirim ke Telegram.

## Log

Output cloudflared ditulis ke `logs/cloudflared-YYYYMMDD-HH.log`. Nama file
mengikuti jam berjalan dan berganti sendiri saat jam berubah — tanpa restart,
tanpa cron. Baris `ERR`/`FTL`/`PNC` juga ikut muncul di log bot sebagai `ERROR`
(dan `WRN` sebagai `WARNING`), jadi masalah tunnel kelihatan tanpa harus buka
file log.

```bash
./scripts/check-tunnel-logs.sh          # error + warning di jam ini
./scripts/check-tunnel-logs.sh 6        # 6 file terakhir
./scripts/check-tunnel-logs.sh all      # semua file
./scripts/check-tunnel-logs.sh follow   # tail -f jam berjalan
```

Exit code `1` berarti ada error yang ketemu, `0` berarti bersih — enak dipakai
di cron atau health check. File log tidak dihapus otomatis; kalau perlu, rotasi
manual, misal `find logs -name 'cloudflared-*.log' -mtime +7 -delete`.
