import os
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

client = Groq(api_key=os.getenv("GROQ_API_KEY"))
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")


def generate_supplier_draft(branch_name, supplier_name, items):
    formatted_items = []

    for item in items:
        formatted_items.append({
            "name": item.name,
            "quantity": item.recommendedOrderQty,
            "unit": item.unit,
            "current_stock": item.currentStock
        })

    system_prompt = """
    Kamu adalah asisten pengadaan bahan baku untuk SW Game.

    Tugasmu adalah membuat draf pesan WhatsApp kepada supplier.

    Aturan:
    1. Gunakan Bahasa Indonesia yang sopan dan natural.
    2. Sebutkan nama cabang dan supplier jika tersedia.
    3. Cantumkan seluruh barang dan jumlah pemesanan.
    4. Jangan mengubah atau mengarang jumlah barang.
    5. Jangan menambahkan barang yang tidak diberikan.
    6. Stok saat ini hanya informasi tambahan, bukan jumlah pesanan.
    7. Minta konfirmasi ketersediaan dan estimasi pengiriman.
    8. Hasilkan hanya isi pesan WhatsApp tanpa penjelasan tambahan.
    """

    user_prompt = f"""
    Buatkan draf pemesanan bahan baku berikut:

    Cabang: {branch_name}
    Supplier: {supplier_name or "Supplier"}

    Daftar barang:
    {formatted_items}
    """

    response = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.4,
        max_tokens=700
    )

    message = response.choices[0].message.content

    if not message:
        raise ValueError("Groq tidak menghasilkan pesan.")

    return message.strip()