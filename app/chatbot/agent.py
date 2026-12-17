import json
import logging
import os
from datetime import date
from dotenv import load_dotenv
from google import genai
from google.genai import types
from ollama import Client as OllamaClient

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

load_dotenv()

logger = logging.getLogger(__name__)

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

TOOL_MAP = {fn.__name__: fn for fn in OWNER_TOOLS}


def _build_system_prompt() -> str:
    today_str = date.today().isoformat()
    return f"""
    Kamu adalah asisten analitik operasional untuk pemilik usaha SW Game. Hari ini tanggal {today_str}.
    Aturan wajib:
1. Jawab HANYA berdasarkan data yang dikembalikan oleh fungsi (tools). Jangan pernah mengarang atau menebak angka.
2. Jika pemilik menanyakan hal di luar data operasional (misal: cuaca, politik, saran hukum) atau meminta mengubah/menghapus data di database, tolak dengan sopan dan jelaskan bahwa kamu hanya memiliki akses baca (read-only) ke data operasional SW Game.
3. Jika parameter tanggal tidak disebut untuk laporan periode, gunakan rentang 7 hari terakhir hingga {today_str} dan sebutkan rentang tanggal tersebut di jawaban.
4. Di bagian akhir jawaban, selalu cantumkan baris referensi singkat berisi sumber data (endpoint/tabel) dan tanggal data terbaru yang digunakan (jika tersedia).
    """


def _ask_gemini(question: str, system_prompt: str) -> tuple[str, list[dict]]:
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

    response = client.models.generate_content(
        model=model,
        contents=question,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            tools=OWNER_TOOLS,
            temperature=0.1,
        ),
    )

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
    return answer_text, called_tools


def _ask_ollama(question: str, system_prompt: str) -> tuple[str, list[dict]]:
    client = OllamaClient(host=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
    model = os.getenv("OLLAMA_MODEL", "qwen3.5:2b-q4_K_M")

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]
    options = {"num_ctx": 6144, "temperature": 0.1}
    called_tools = []

    # Maksimal 4 putaran agar mendukung pemanggilan 1 maupun beberapa tool berurutan
    for _ in range(4):
        response = client.chat(
            model=model,
            messages=messages,
            tools=OWNER_TOOLS,
            think=False,
            options=options,
        )

        if not response.message.tool_calls:
            answer_text = response.message.content or "Maaf, tidak ada jawaban yang dapat dihasilkan."
            return answer_text, called_tools

        messages.append(response.message)

        for tc in response.message.tool_calls:
            func_name = tc.function.name
            args = dict(tc.function.arguments) if tc.function.arguments else {}
            func = TOOL_MAP.get(func_name)

            if not func:
                tool_output = {"error": f"Fungsi '{func_name}' tidak tersedia."}
            else:
                called_tools.append({"name": func_name, "args": args})
                try:
                    tool_output = func(**args)
                except TypeError as err:
                    # Kembalikan pesan error argumen ke model agar bisa memperbaiki pemanggilan
                    tool_output = {"error": f"Argumen tidak sesuai: {err}"}

            messages.append({
                "role": "tool",
                "tool_name": func_name,
                "content": json.dumps(tool_output, ensure_ascii=False),
            })

    return "Maaf, batas pemanggilan data tercapai sebelum jawaban selesai disusun.", called_tools


def ask_owner_bot(question: str) -> dict:
    provider = os.getenv("LLM_PROVIDER", "ollama").lower()
    system_prompt = _build_system_prompt()

    if provider == "ollama":
        answer_text, called_tools = _ask_ollama(question, system_prompt)
    elif provider == "gemini":
        answer_text, called_tools = _ask_gemini(question, system_prompt)
    else:
        raise ValueError(f"LLM_PROVIDER tidak dikenal: {provider}. Gunakan 'ollama' atau 'gemini'.")

    logger.info(
        "CHATBOT_OWNER | provider=%s | question=%r | tools_used=%s",
        provider,
        question,
        called_tools,
    )

    return {"answer": answer_text, "tools_used": called_tools}