# Provider

Provider adalah situs penjual tiket yang dibaca bot. Semuanya bukan sistem KAI
langsung, jadi angkanya bisa telat sampai sekitar setengah jam. `booking.kai.id`,
sumber aslinya, tutup sejak Desember 2026.

**Pakai sebanyak mungkin.** Tiap situs memperbarui datanya di menit yang berbeda,
jadi gabungan beberapa provider lebih cepat menangkap kursi baru.

## Pilihan

Status per 25 Desember 2026. Hasil di jaringanmu bisa berbeda.

| Nama di config | Situs | Jalan di server? | Catatan |
|---|---|---|---|
| `tickethub` | TicketHub.co.id | ✅ Langsung | Harga yang dipakai adalah tarif KAI, tanpa biaya layanan |
| `tiketkeretaapi` | TiketKeretaApi.com | ✅ Langsung | Hasilnya disimpan situsnya sekitar 30 menit |
| `bookingtogo` | BookingToGo.com | ✅ Langsung | Perlu `./setup.sh --browser`. Browser dibuka tiap cek, sekitar 7 detik per rute dan lebih dari 500 MB RAM |
| `traveloka` | Traveloka.com | ⚠️ Tergantung IP | IP yang ditolak mendapat HTTP 405. Cookie sesi bawaan ada di `traveloka.py`; kalau kedaluwarsa, balasannya 401 |
| `tiketkai` | TiketKai.com | ⚠️ Perlu proxy | IP server mendapat HTTP 403, koneksi rumah bisa. Terlalu sering mencari mendapat HTTP 429 |
| `tiketcom` | Tiket.com | ⚠️ Tergantung IP | Diterima dari satu server, ditolak dari server lain |
| `bookingkai` | booking.kai.id | ❌ Tutup | Hanya menampilkan pengumuman pindah ke aplikasi Access by KAI. Kodenya disimpan kalau situsnya dibuka lagi |

Cek sendiri dari servermu:

```bash
.venv/bin/python main.py search GMR BD 2027-01-31 --providers tickethub,tiketcom,traveloka
```

## Proxy

`traveloka`, `tiketkai`, dan `tiketcom` biasanya mau menerima koneksi rumah. Kalau
punya laptop atau PC yang menyala di rumah, jalankan proxy SOCKS5 di sana dan
hubungkan ke server lewat VPN seperti Tailscale:

```yaml
telegram:
  bot_token: "YOUR_BOT_TOKEN"
  chat_id: "YOUR_CHAT_ID"
trains:
  - name: BENGAWAN
    origin: LPN
    destination: CKR
    date: "2027-01-31"
    providers:
      - tickethub
      - tiketkeretaapi
      - name: traveloka
        proxy_url: "socks5h://user:password@100.x.y.z:1080"
```

Biarkan `tickethub` dan `tiketkeretaapi` tanpa proxy. Kalau semua lewat proxy yang
sama lalu proxy itu mati, semuanya ikut mati. Jangan membuka proxy ke internet
tanpa login.

## Seberapa baru angkanya

Tidak ada provider yang realtime seperti `booking.kai.id` dulu. Pada 25 Desember
2026 pukul 16.05-16.39, aplikasi Access by KAI dibaca tiap dua menit dan enam situs
penjual tiap menit, untuk Gambir-Bandung dua arah. Angka di KAI berubah 13 kali,
sedangkan tiap situs hanya memperbarui datanya nol sampai dua kali per arah.

| Sumber | Sama dengan KAI | Data Gambir-Bandung diperbarui |
|--------|-----------------|--------------------------------|
| tiketkeretaapi | 76% | 16.30 |
| tiketcom | 73% | 16.05, 16.08 |
| traveloka | 73% | 16.31 |
| tiketkai | 69% | 16.14 |
| tickethub | 64% | 16.23 |
| bookingtogo | 61% | 16.05, 16.38 |

Selisih persentasenya terlalu kecil untuk menentukan juara: ini satu rute, satu
sore. Yang lebih berpengaruh adalah menit pembaruannya. Parahyangan 07:35 subkelas
AD sempat terbuka di KAI dari sekitar 16.08 sampai 16.20, dan hanya `tiketcom` serta
`tiketkai` yang menangkapnya. Waktu terbuka lagi sekitar 16.30, yang langsung
menampilkan angka baru adalah `tiketkeretaapi` dan `traveloka`.

Urutannya juga bisa terbalik dalam hitungan menit. Pukul 16.53, `bookingtogo` sama
dengan KAI di 10 dari 11 kereta, sedangkan lima provider lain 5 dari 11. Waktu itu
hanya `bookingtogo` yang sudah menampilkan 2 kursi Pangandaran 21:54 subkelas AB.

Artinya buat config:

- **Pakai sebanyak mungkin provider.** Sendirian, satu provider bisa telat sampai
  sekitar setengah jam. Karena menit pembaruannya berbeda, gabungan semuanya
  memperkecil jeda itu.
- **Interval 60 detik tidak membuat angkanya lebih baru.** Interval pendek hanya
  memperkecil jeda setelah provider memperbarui datanya.
- **Alarm palsu tetap mungkin.** Provider bisa masih menulis sisa kursi yang di KAI
  sudah habis. Cek Access by KAI sebelum mengandalkan notifikasi.

## Batas pemakaian

Tidak satu pun dari ini API resmi untuk publik. `robots.txt` TiketKeretaApi.com
(`/train/*`) dan Tiket.com (`*/ms-gateway`) meminta bot tidak merayapi jalur yang
dipakai provider di atas. `bookingtogo` hanya membuka halaman pencarian yang boleh
dirayapi, tapi halaman itu mengambil data dari host API yang tertutup untuk bot.
Pakai untuk kebutuhan pribadi, jangan turunkan interval di bawah 60 detik, dan
berhenti kalau situsnya menolak. Situs yang menjaga pencariannya dengan verifikasi
anti-bot, misalnya Mister Aladin dan HotelMurah, sengaja tidak didukung. Untuk
layanan publik atau komersial, daftar sebagai mitra KAI atau lewat agregator resmi.
