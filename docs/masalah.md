# Kalau ada masalah

Mulai dari sini. Perintah ini mengecek config, Telegram, dan tiap provider, lalu
menulis apa yang gagal:

```bash
.venv/bin/python main.py check
```

| Pesan | Artinya | Yang dilakukan |
|---|---|---|
| `config.yml tidak ada` | Belum ada config | `.venv/bin/python main.py init` |
| `Kereta '...' tidak ada di ...` | Nama atau rute salah | Pakai salah satu nama di pesan itu, atau `name: any` |
| `chat not found` | Bot belum pernah kamu kirimi pesan | Buka bot di Telegram, kirim `/start` |
| `Unauthorized` | Token bot salah | Salin ulang dari @BotFather |
| `terminated by other getUpdates request` | Dua notifier memakai token yang sama | Matikan salah satunya |
| `no trains; check the station codes and date` | Rute atau tanggal belum dijual | Cek kode stasiun dengan `main.py stations` |
| HTTP 403 (TiketKai, Tiket.com), 405 (Traveloka) | IP server ditolak situsnya | Isi `proxy_url`, lihat [provider.md](provider.md#proxy) |
| HTTP 429 (TiketKai) | Terlalu sering mencari | Naikkan `interval` |
| `bookingtogo butuh browser` | Browser belum dipasang | `./setup.sh --browser` |
| `only shows the 'Access by KAI app only' notice` | booking.kai.id tutup | Hapus `bookingkai` dari config |

**Semua provider gagal di menit yang sama?** Biasanya semuanya lewat satu proxy, dan
proxy itu mati.

**Ada notifikasi, tapi di Access by KAI habis?** Data provider bisa telat sampai
sekitar setengah jam. Lihat [provider.md](provider.md#seberapa-baru-angkanya).

**Bot diam saja?** Bot hanya mengirim pesan kalau ada kursi. Kirim `/status` untuk
melihat hasil cek terakhir. Kalau tidak dibalas, lihat log:
`journalctl -u tiket-kereta-notifier -n 50`.
