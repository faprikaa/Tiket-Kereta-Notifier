# Panduan untuk agent

Bot Telegram yang memantau sisa kursi kereta. Python 3.10+, asyncio, tanpa database.
Tiap pasangan kereta dan provider punya satu loop: ambil data, saring, kirim pesan
kalau ada kursi.

## Perintah

```bash
./setup.sh                                        # siapkan .venv
.venv/bin/pip install -r requirements-dev.txt     # sekali saja, untuk test
.venv/bin/python -m pytest                        # offline, kurang dari 5 detik
.venv/bin/python main.py search GMR BD 2027-01-31 --json   # data asli, tanpa Telegram
```

`search` keluar dengan 0 kalau minimal satu provider berhasil, 1 kalau semua gagal,
2 kalau argumennya salah. Untuk membantu orang memasang bot, ikuti README. `init`
butuh jawaban dari orangnya; tanpa terminal interaktif, salin `config.yml.example`
ke `config.yml` dan minta dia mengisi token sendiri.

## Peta kode

| File | Isi |
|---|---|
| `main.py`, `notifier/cli.py` | Perintah terminal dan kode keluar |
| `notifier/app.py` | `run()`: cek awal, scheduler, polling atau webhook |
| `notifier/config.py` | Baca dan validasi `config.yml` |
| `notifier/wizard.py`, `notifier/stations.py` | `init` dan pencarian kode stasiun |
| `notifier/providers/__init__.py` | `PROVIDERS`, daftar semua provider |
| `notifier/providers/base.py` | Loop, filter, dan isi pesan. Sama untuk semua provider |
| `notifier/providers/<nama>.py` | Cara membaca satu situs |
| `notifier/providers/browser_queue.py`, `bookingkai_parse.py` | Khusus `bookingkai`, situsnya sedang tutup |
| `notifier/bot_commands.py`, `notifier/telegram_client.py` | Perintah bot dan API Telegram |
| `notifier/tunnel.py`, `notifier/webhook_server.py` | Mode webhook, opsional |
| `scripts/check_browser.py` | Cek browser untuk `bookingtogo` bisa terbuka |
| `scripts/probe_bookingkai_*.py` | Uji manual ke booking.kai.id, bukan test |

## Menambah provider

1. Buat `notifier/providers/<nama>.py`. Contoh paling pendek: `tickethub.py`. Isi
   `provider_key`, `emoji`, `_fetch()`, dan `_parse_trains()` yang terpisah supaya bisa
   dites tanpa jaringan.
2. Daftarkan kelasnya di `_ALL` dalam `notifier/providers/__init__.py`.
3. Tambahkan namanya ke tiga `enum` di `config.schema.json` dan ke tabel di
   `docs/provider.md`. Test gagal kalau lupa.
4. Tulis test parser di `tests/test_providers.py` dengan potongan data asli.
5. Coba ke situsnya: `main.py search GMR BD <tanggal> --providers <nama>`.

## Aturan yang tidak boleh rusak

- **Gagal tidak sama dengan habis.** `_fetch()` harus melempar error kalau halamannya
  diblokir, rusak, atau kosong. Daftar kosong terbaca sebagai "tiket habis" oleh orang
  yang sedang menunggu.
- **Label kursi yang tidak dikenal dianggap habis**, supaya tidak ada alarm palsu.
- **Satu provider mati tidak menghentikan yang lain.**
- **Kode keluar 2 berarti config salah.** Service systemd tidak mengulang kode ini.
- **Token bot tidak boleh muncul di log, error, atau commit.** URL API Telegram memuat
  token, jadi jangan mencatat URL-nya.

## Batas

- Jangan membaca atau menampilkan isi `config.yml` tanpa diminta. Isinya token bot.
- Jangan menjalankan `main.py` tanpa perintah atau `check --send` untuk mencoba-coba:
  keduanya mengirim pesan ke Telegram pengguna, dan dua bot dengan token yang sama
  saling berebut pesan. Pakai `search`.
- Jangan menambah provider yang pencariannya dijaga CAPTCHA, login, atau verifikasi
  bot. Jangan menurunkan batas interval 60 detik. Alasannya di `docs/provider.md`.
- HTTP 403 atau 405 dari server biasanya soal IP, bukan kode yang rusak. Coba dari
  koneksi rumah sebelum mengubah parser.

## Gaya

- Komentar kode dan log dalam bahasa Inggris. Dokumentasi dan pesan untuk pengguna
  dalam bahasa Indonesia sehari-hari.
- Komentar menjelaskan alasan, bukan mengulang kode.
- Perilaku yang berubah: perbarui test dan dokumen di commit yang sama.
