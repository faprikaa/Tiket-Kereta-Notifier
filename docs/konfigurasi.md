# Konfigurasi

Cara termudah adalah `.venv/bin/python main.py init`. Untuk mengubahnya nanti, edit
`config.yml`, lalu cek dengan `.venv/bin/python main.py check`.

```yaml
telegram:
  bot_token: "YOUR_BOT_TOKEN"
  chat_id: "YOUR_CHAT_ID"

trains:
  # Satu kereta, dengan batas harga dan jam
  - name: BENGAWAN
    origin: LPN
    destination: CKR
    date: "2027-01-31"
    interval: 300
    max_price: 350000
    min_departure_hour: 6
    max_departure_hour: 14
    notes: "Pulang kampung"
    providers:
      - tickethub
      - tiketkeretaapi

  # Semua kereta di satu rute
  - name: any
    origin: GMR
    destination: YK
    date: "2027-02-05"
    providers:
      - tickethub
      - name: traveloka
        proxy_url: "socks5h://127.0.0.1:1080"
```

## Isian kereta

| Isian | Wajib | Keterangan |
|---|---|---|
| `name` | Ya | Nama kereta, boleh sebagian. `any` atau `*` untuk semua kereta |
| `origin`, `destination` | Ya | Kode stasiun. Cari dengan `main.py stations <kota>` |
| `date` | Ya | Tanggal berangkat, `YYYY-MM-DD`. Kereta yang tanggalnya lewat dilewati |
| `providers` | Ya | Sumber data, lihat [provider.md](provider.md) |
| `interval` | | Jarak antar cek dalam detik. Bawaan 300, minimal 60 |
| `max_price` | | Harga maksimal per orang dalam rupiah |
| `min_departure_hour` | | Jam berangkat paling awal, 0-23 |
| `max_departure_hour` | | Jam berangkat paling akhir, 0-23. `14` berarti sampai 14:59 |
| `notes` | | Catatan yang ikut tampil di notifikasi |

Stasiun yang dipilih berpengaruh. Lempuyangan (`LPN`) dan Yogyakarta (`YK`),
misalnya, bisa punya daftar kereta yang berbeda.

## Isian lain

- `telegram.chat_id`: hanya chat ini yang bisa memerintah bot. Kalau diisi ID grup,
  semua anggota grup bisa.
- `webhook`: bawaannya mati. Lihat [webhook.md](webhook.md).
- `browser.headless`: hanya dipakai provider `bookingkai`, yang sedang tutup.
- Bentuk lama, `provider` dan `proxy_url` langsung di bawah kereta, masih terbaca.

## Keamanan

- `config.yml` berisi token bot dan tidak ikut ke git. Jangan membagikannya.
- Log bisa berisi chat ID dan isi perintah, jadi periksa dulu sebelum dibagikan.
- Log dari versi sebelum 25 Desember 2026 bisa memuat token bot di baris
  `HTTP Request: ... api.telegram.org`. Kalau pernah membagikan log lama, ganti
  token lewat `/revoke` di @BotFather.
