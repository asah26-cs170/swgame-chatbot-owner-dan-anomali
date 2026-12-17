import asyncio
from datetime import datetime
import json
import os
from zoneinfo import ZoneInfo

from google import genai
from google.genai import types
from ollama import AsyncClient as OllamaAsyncClient

from app.chatbot.tools import ALL_TOOLS

TOOL_MAP = {fn.__name__: fn for fn in ALL_TOOLS}


def _build_system_prompt() -> str:
    hari_ini = datetime.now(ZoneInfo("Asia/Jakarta")).strftime("%Y-%m-%d")
    return (
        f"Kamu adalah asisten analitik inventaris dan penjualan. Tanggal hari ini: {hari_ini}.\n"
        "Gunakan tool yang tersedia untuk menjawab pertanyaan seputar stok bahan, menu terlaris, "
        "margin, laba periode, dan hasil stok opname.\n"
        "Aturan wajib:\n"
        "1. Jangan pernah mengarang angka atau nama item; selalu ambil dari hasil tool.\n"
        "2. Jika hasil tool memiliki field 'catatan' atau 'pesan', sampaikan informasi tersebut ke pengguna.\n"
        "3. Jawab dengan ringkas, terstruktur, dan mudah dibaca."
    )


async def _ask_ollama(user_message: str) -> str:
    client = OllamaAsyncClient(host=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"))
    model = os.getenv("OLLAMA_MODEL", "qwen3.5:2b-q4_K_M")

    messages = [
        {"role": "system", "content": _build_system_prompt()},
        {"role": "user", "content": user_message},
    ]
    options = {"num_ctx": 6144, "temperature": 0.1}

    response = await client.chat(
        model=model,
        messages=messages,
        tools=ALL_TOOLS,
        think=False,
        options=options,
    )

    if response.message.tool_calls:
        messages.append(response.message)

        for tc in response.message.tool_calls:
            func = TOOL_MAP.get(tc.function.name)
            if not func:
                continue

            args = tc.function.arguments or {}
            result = await asyncio.to_thread(func, **args)

            messages.append({
                "role": "tool",
                "tool_name": tc.function.name,
                "content": json.dumps(result, ensure_ascii=False),
            })

        final_res = await client.chat(
            model=model,
            messages=messages,
            think=False,
            options=options,
        )
        return final_res.message.content

    return response.message.content


async def _ask_gemini(user_message: str) -> str:
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")

    response = await client.aio.models.generate_content(
        model=model,
        contents=user_message,
        config=types.GenerateContentConfig(
            system_instruction=_build_system_prompt(),
            tools=ALL_TOOLS,
            temperature=0.1,
        ),
    )
    return response.text


async def generate_chat_reply(user_message: str) -> dict:
    provider = os.getenv("LLM_PROVIDER", "ollama").lower()

    if provider == "ollama":
        reply = await _ask_ollama(user_message)
    elif provider == "gemini":
        reply = await _ask_gemini(user_message)
    else:
        raise ValueError(f"LLM_PROVIDER tidak valid: {provider}")

    return {"provider": provider, "reply": reply}