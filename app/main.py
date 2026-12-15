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

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import chatbot_router, anomaly_router, supplier_router

app = FastAPI(
    title="SW Game AI Inventory Assistant & Anomaly Detection API",
    description="Backend layanan chatbot inventaris, deteksi anomali stok opname, dan AI Supplier Draft.",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chatbot_router.router)
app.include_router(anomaly_router.router)
app.include_router(supplier_router.router)


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}
