from dotenv import load_dotenv
load_dotenv()

from app.routers import chatbot_router, anomaly_router
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.fs_client import close_fs_client
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    close_fs_client()

app = FastAPI(
    title="SW Game AI Inventory Assistant & Anomaly Detection API",
    description="Backend layanan chatbot inventaris (Gemini) dan deteksi anomali stok opname (Robust Z-Score).",
    version="1.0.0",
    lifespan=lifespan,
)

# Mengizinkan request dari aplikasi Frontend / Fullstack
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Ganti dengan domain spesifik FS saat production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mendaftarkan router chatbot dan deteksi anomali
app.include_router(chatbot_router.router)
app.include_router(anomaly_router.router)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}