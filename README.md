# SW Game AI Inventory Assistant & Anomaly Detection API

Layanan backend berbasis **FastAPI** untuk sistem manajemen inventaris dan analitik operasional mitra UMKM **SW Game**. Layanan ini terhubung dengan REST API dari tim **Fullstack (FS)** dan menggabungkan dua modul utama:

1. **AI Owner & Inventory Chatbot (`POST /api/v1/chat/owner`):** Asisten tanya-jawab operasional berbasis *deterministic tool calling* untuk mengecek stok bahan baku, peringatan stok menipis, menu terlaris, estimasi HPP & margin menu, laba periode, serta ringkasan stok opname. Mendukung perpindahan mesin LLM antara **Ollama (lokal)** dan **Google Gemini API (cloud)**.
2. **Stock Opname Anomaly Detection (`POST /anomaly/detect`):** Modul deteksi penyimpangan stok fisik menggunakan metode **Robust Z-Score** (kalibrasi *median* dan *MAD*) untuk mengklasifikasikan anomali stok lengkap dengan skor signifikansi dan narasi penjelasan otomatis.

---

## Struktur Proyek

```text
sw-game-ai/
├── app/
│   ├── anomaly/
│   │   ├── detector.py          # Kalibrasi median/MAD, skor Robust Z-Score, & narasi penjelasan
│   │   └── service.py           # Pipeline inferensi deteksi anomali
│   ├── chatbot/
│   │   ├── agent.py             # Orkestrasi LLM (Ollama / Gemini) & pemanggilan tool
│   │   └── tools.py             # Fungsi deterministik untuk query data dari API Fullstack
│   ├── routers/
│   │   ├── anomaly_router.py    # Endpoint deteksi anomali stok opname
│   │   └── chatbot_router.py    # Endpoint tanya-jawab chatbot owner
│   ├── services/
│   │   └── llm_service.py       # Modul layanan LLM
│   ├── fs_client.py             # HTTP client untuk komunikasi ke REST API Fullstack
│   ├── main.py                  # Entry point FastAPI & konfigurasi CORS
│   └── schemas.py               # Skema validasi request & response (Pydantic)
├── data/
│   ├── eval_chatbot_results.json
│   ├── StockInItem.csv
│   └── StockOpnameItem.csv
├── models/                      # Artefak parameter kalibrasi Robust Z-Score
├── notebook/
│   └── deteksi_anomali.ipynb    # Eksperimen & evaluasi model deteksi anomali
├── scripts/                     # Skrip utilitas & pengujian
├── .env.example                 # Templat variabel lingkungan
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Prasyarat & Instalasi

1. **Clone repositori dan masuk ke direktori proyek:**
   ```bash
   git clone https://github.com/asah26-cs170/swgame-chatbot-owner-dan-anomali.git sw-game-ai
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

3. **Instal seluruh dependensi Python:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Siapkan Provider LLM (pilih salah satu sesuai kebutuhan):**
   * **Opsi A — LLM Lokal via Ollama (Gratis, Offline, Tanpa API Key):**
     1. Unduh dan instal Ollama dari [ollama.com/download](https://ollama.com/download) (atau via Windows PowerShell: `winget install Ollama.Ollama`).
     2. Unduh model Qwen terkuantisasi (~1,9 GB, dapat berjalan di GPU maupun RAM laptop CPU-only):
        ```bash
        ollama pull qwen3.5:2b-q4_K_M
        ```
     3. Pastikan layanan Ollama aktif di latar belakang (`http://localhost:11434`).
   * **Opsi B — Cloud API via Google Gemini (Tanpa Instalasi Model Lokal):**
     1. Siapkan API Key dari Google AI Studio.
     2. Atur `LLM_PROVIDER=gemini` pada file `.env`.

5. **Konfigurasi variabel lingkungan:**
   Salin `.env.example` menjadi `.env`, lalu sesuaikan nilainya:
   ```bash
   cp .env.example .env
   ```
   Contoh isi file `.env`:
   ```env
   # Pilihan provider LLM: "ollama" (lokal) atau "gemini" (cloud)
   LLM_PROVIDER=ollama

   # Konfigurasi Ollama (wajib jika LLM_PROVIDER=ollama)
   OLLAMA_BASE_URL=http://localhost:11434
   OLLAMA_MODEL=qwen3.5:2b-q4_K_M

   # Konfigurasi Gemini API (wajib jika LLM_PROVIDER=gemini)
   GEMINI_API_KEY=<API_KEY_GEMINI_ANDA>
   GEMINI_MODEL=gemini-3.5-flash-lite

   # Konfigurasi koneksi ke REST API Fullstack (sesuaikan dengan .env.example)
   FS_API_BASE_URL=http://localhost:3000/api/data
   FS_API_KEY=<TOKEN_INTERNAL_FS_JIKA_ADA>

   # Opsional: aktifkan perhitungan HPP dari riwayat stock-in ("true" / "false")
   ENABLE_STOCK_IN_COST=false
   ```

---

## Menjalankan Server & Menguji API

Jalankan server FastAPI dari direktori root proyek (`sw-game-ai/`):

```bash
uvicorn app.main:app --reload
```

Setelah server aktif, dokumentasi interaktif (**Swagger UI**) dapat diakses melalui:
* `http://127.0.0.1:8000/docs`

### Contoh Pengujian Chatbot via cURL

```bash
curl -X POST "http://127.0.0.1:8000/api/v1/chat/owner" \
  -H "Content-Type: application/json" \
  -d '{"question": "Bahan baku apa saja yang stoknya menipis?"}'
```

Contoh pertanyaan lain yang didukung oleh *tools* chatbot:
* *"Berapa sisa stok kopi dan susu saat ini?"*
* *"Apa 5 menu terlaris dalam 7 hari terakhir?"*
* *"Tampilkan ringkasan hasil stok opname minggu ini dan bahan yang perlu dicek."*
* *"Bagaimana estimasi laba kotor minggu ini?"*

---

## Ringkasan Endpoint Utama

| Method | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/health` | Cek status kesehatan layanan API. |
| `POST` | `/api/v1/chat/owner` | Mengirim pertanyaan operasional (`{"question": "..."}`) dan menerima jawaban berbasis data aktual beserta daftar `tools_used`. |
| `POST` | `/anomaly/detect` | Menjalankan kalibrasi/inferensi Robust Z-Score (mendukung filter `target_opname_id`, `z_threshold`, dan `only_anomalies`). |

### Catatan Integrasi Frontend / Fullstack (FS)
* Layanan AI mengambil data operasional secara *read-only* melalui endpoint REST API Fullstack (`app/fs_client.py`), bukan melalui koneksi langsung ke database. Pastikan server API Fullstack sudah berjalan sebelum menguji endpoint chatbot.
* Respons teks (`answer`) dari endpoint `/api/v1/chat/owner` menggunakan format Markdown dengan karakter `\n` standar JSON; render menggunakan parser Markdown atau CSS `white-space: pre-wrap` pada antarmuka pengguna.
* Setelah sesi stok opname baru selesai disubmit, panggil endpoint `/anomaly/detect/{opname_id}` agar status anomali dan penjelasannya diperbarui dan siap dibaca oleh chatbot.