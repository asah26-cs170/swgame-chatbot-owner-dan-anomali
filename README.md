# SW Game AI Inventory Assistant & Anomaly Detection API

Layanan backend berbasis **FastAPI** untuk sistem manajemen inventaris mitra UMKM **SW Game**. Repositori ini menggabungkan dua modul utama di atas basis data **Neon PostgreSQL**:
1. **AI Inventory Chatbot:** Asisten tanya-jawab inventaris berbasis **Gemini API** yang terhubung dengan *deterministic SQL query tools* untuk menjawab kondisi stok secara akurat.
2. **Stock Opname Anomaly Detection:** Modul deteksi penyimpangan stok fisik menggunakan metode **Robust Z-Score** (kalibrasi *median* & *MAD*) untuk mengklasifikasikan `anomali_mendadak` dan `bias_sistematik` lengkap dengan peringkat signifikansi dan penjelasan otomatis.

---

## Struktur Proyek

```text
root/
├── app/
│   ├── main.py                  # Kode FastAPI
│   ├── database.py              # Koneksi ke Neon PostgreSQL (read-only & read-write)
│   ├── chatbot/
│   │   ├── agent.py             # Agent chatbot dan pemanggilan tool
│   │   └── tools.py             # Kode function calling untuk tabel database
│   ├── anomaly/
│   │   ├── detector.py          # Kalibrasi median/MAD, skor Robust Z-Score, & narasi penjelasan
│   │   ├── repository.py        # Query historis opname & update flag isAnomaly ke PostgreSQL
│   │   └── service.py           # Pipeline deteksi anomali
│   └── routers/
│       ├── chatbot.py           # Endpoint tanya-jawab chatbot
│       └── anomaly.py           # Endpoint pemicu deteksi anomali stok opname
├── notebooks/                   # Eksplorasi prompt & eksperimen model (Robust Z-Score)
├── .env.example                 # Templat variabel lingkungan
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Prasyarat & Instalasi

1. **Clone repositori dan masuk ke direktori proyek:**
   ```bash
   git clone https://github.com/asah26-cs170/swgame-chatbot-owner-dan-anomali.git
   cd sw-game-ai
   ```

2. **Buat dan aktifkan virtual environment (Python 3.11+):**
   ```bash
   python -m venv .venv
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   # Linux / macOS:
   source .venv/bin/activate
   ```

3. **Instal seluruh dependensi:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Konfigurasi variabel lingkungan:**
   Salin `.env.example` menjadi `.env`, lalu isi kredensial aktual:
   ```bash
   cp .env.example .env
   ```
   Isi file `.env`:
   ```env
   DATABASE_URL="postgresql://<user>:<password>@<neon-pooler-host>/<dbname>?sslmode=require"
   GEMINI_API_KEY="<API_KEY_GEMINI_ANDA>"
   ```

---

## Menjalankan Server Lokal

Jalankan server dari direktori `root/`:

```bash
uvicorn app.main:app --reload
```

Setelah server berjalan, dokumentasi interaktif API (**Swagger UI**) dapat diakses melalui:
* `http://127.0.0.1:8000/docs`

---

## Ringkasan Endpoint Utama

| Method | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/health` | Cek status kesehatan layanan API. |
| `POST` | `/chatbot/...` | Mengirim pertanyaan inventaris dan menerima jawaban berbasis data aktual dari Gemini. |
| `POST` | `/anomaly/detect` | Menjalankan kalibrasi/inferensi Robust Z-Score (mendukung filter `target_opname_id`, `z_threshold`, dan `only_anomalies`) serta menyimpan hasil ke `StockOpnameItem`. |
| `POST` | `/anomaly/detect/{opname_id}` | Shortcut untuk memicu deteksi anomali pada satu sesi `opname_id` tertentu. |

### Catatan Integrasi Frontend / Fullstack (FS)
* Respons teks dari endpoint chatbot menggunakan format Markdown dengan karakter `\n` standar JSON; render menggunakan parser Markdown atau CSS `white-space: pre-wrap` pada antarmuka pengguna.
* Setelah sesi stok opname baru selesai disubmit ke database, panggil endpoint `/anomaly/detect/{opname_id}` agar kolom `isAnomaly` dan `explanation` pada tabel `StockOpnameItem` otomatis diperbarui dan siap dibaca oleh chatbot.
