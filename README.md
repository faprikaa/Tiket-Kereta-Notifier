# Tiket Kereta Notifier

Bot Telegram yang memantau sisa kursi kereta api dan mengirim pesan begitu ada kursi.

```text
🚂 #1 Pangandaran
📍 BD→GMR [2026-12-26]
✅ Tersedia! (1 found) via bookingtogo

• Pangandaran [Eksekutif (AB)]
  💺 2 seats @ Rp175.000
```

Datanya dari situs penjual tiket, bukan langsung dari KAI, jadi bisa telat sampai
sekitar setengah jam. `booking.kai.id` tutup sejak Desember 2026.
[Selengkapnya](docs/provider.md).

## Pasang

Butuh Linux atau macOS dengan Python 3.10 atau lebih baru.

```bash
git clone https://github.com/faprikaa/Tiket-Kereta-Notifier.git
cd Tiket-Kereta-Notifier
./setup.sh
```

Coba dulu tanpa Telegram:

```bash
.venv/bin/python main.py search GMR BD 2027-01-31
```

Kalau hasilnya muncul, buat config dan mulai memantau. `init` menuntunmu membuat bot
Telegram, mencari kode stasiun, dan memilih kereta.

```bash
.venv/bin/python main.py init
.venv/bin/python main.py check --send   # tes semuanya, termasuk kirim pesan
.venv/bin/python main.py                # mulai, Ctrl+C untuk berhenti
```

Supaya terus jalan di server, juga setelah restart:

```bash
./setup.sh --service
```

Lebih suka container? Lihat [docs/docker.md](docs/docker.md).

## Perintah

| Di terminal: `.venv/bin/python main.py ...` | |
|---|---|
| `init` | Buat `config.yml` lewat tanya jawab |
| `search <asal> <tujuan> <tanggal>` | Cari kursi sekali jalan. `--json` untuk skrip |
| `stations <kota>` | Cari kode stasiun |
| `check` | Cek config, Telegram, dan provider |
| tanpa perintah | Mulai memantau |

| Di Telegram | |
|---|---|
| `/list` | Daftar kereta yang dipantau beserta nomornya |
| `/check [nomor]` | Cek kursi sekarang |
| `/all <nomor>` | Semua kereta di rute itu |
| `/status [nomor]` | Hasil cek terakhir |
| `/history <nomor> [jumlah]` | Riwayat cek |
| `/toggle <nomor>` | Jeda atau lanjutkan |
| `/sleep <nomor> <menit>` | Jeda sementara. `0` untuk membatalkan |

Satu kereta dengan tiga provider mendapat tiga nomor. Jeda dan riwayat hilang kalau
bot di-restart.

## Dokumentasi

- [Konfigurasi](docs/konfigurasi.md): semua isian `config.yml`
- [Provider](docs/provider.md): pilihan sumber data, proxy, dan seberapa baru angkanya
- [Kalau ada masalah](docs/masalah.md)
- [Docker](docs/docker.md) dan [webhook](docs/webhook.md)
- [AGENTS.md](AGENTS.md): peta kode, untuk AI agent dan siapa pun yang mau mengubahnya

Pakai untuk kebutuhan pribadi dengan interval minimal 60 detik. Alasannya ada di
[batas pemakaian](docs/provider.md#batas-pemakaian).

## Lisensi

MIT
