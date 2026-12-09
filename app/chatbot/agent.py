import json
import os
from datetime import date
from google import genai
from google.genai import types
from app.database import get_ro_connection, get_rw_connection
from app.chatbot.tools import (
    cek_stok_bahan,
    bahan_stok_menipis,
    menu_terlaris,
    margin_menu,
    menu_margin_terendah,
    laba_periode,
    ringkasan_stok_mingguan,
    daftar_perlu_dicek,
)
from dotenv import load_dotenv

load_dotenv()
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))

OWNER_TOOLS = [
    cek_stok_bahan,
    bahan_stok_menipis,
    menu_terlaris,
    margin_menu,
    menu_margin_terendah,
    laba_periode,
    ringkasan_stok_mingguan,
    daftar_perlu_dicek,
]

def ask_owner_bot(question: str) -> dict:
    today_str = date.today().isoformat()
    system_prompt = f"""
    Kamu adalah asisten analitik operasional untuk pemilik usaha SW Game. Hari ini tanggal {today_str}.
    Aturan wajib:
    1. Jawab HANYA berdasarkan data yang dikembalikan oleh fungsi (tools). Jangan pernah mengarang atau menebak angka.
    2. Jika pemilik menanyakan hal di luar data operasional (misal: cuaca, politik, saran hukum) atau meminta mengubah/menghapus data di database, tolak dengan sopan dan jelaskan bahwa kamu hanya memiliki akses baca (read-only) ke data operasional SW Game.
    3. Jika parameter tanggal tidak disebut untuk laporan periode, gunakan rentang 7 hari terakhir hingga {today_str} dan sebutkan rentang tanggal tersebut di jawaban.
    4. Di bagian akhir jawaban, selalu cantumkan baris referensi singkat berisi nama tabel sumber dan tanggal data terbaru yang digunakan.
    """

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=OWNER_TOOLS,
            temperature=0.1,
        ),
    )

    # Kumpulkan nama fungsi yang dipanggil dari riwayat percakapan otomatis SDK
    called_tools = []
    if response.automatic_function_calling_history:
        for content in response.automatic_function_calling_history:
            for part in content.parts:
                if part.function_call:
                    called_tools.append({
                        "name": part.function_call.name,
                        "args": part.function_call.args,
                    })

    answer_text = response.text or "Maaf, tidak ada jawaban yang dapat dihasilkan."

    # Simpan log ke tabel AiLog
    conn = get_rw_connection()
    try:
        conn.execute(
            'INSERT INTO "AiLog" ("kind", "input", "output") VALUES (%s, %s, %s)',
            (
                "CHATBOT_OWNER",
                json.dumps(question),  # parameter $2 yang bertipe json/jsonb
                json.dumps({"answer": answer_text, "tools": called_tools}),
        ),
        )
        conn.commit()
    finally:
        conn.close()

    return {"answer": answer_text, "tools_used": called_tools}