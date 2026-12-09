from app.chatbot.agent import ask_owner_bot
from app.schemas import ChatRequest, ChatResponse
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/api/v1/chat", tags=["Chatbot Owner"])


@router.post("/owner", response_model=ChatResponse)
def chat_with_owner_bot(payload: ChatRequest):
  try:
    result = ask_owner_bot(payload.question)
    return ChatResponse(
        answer=result["answer"],
        tools_used=result.get("tools_used", []),
    )
  except Exception as e:
    raise HTTPException(
        status_code=500, detail=f"Gagal memproses pertanyaan: {str(e)}"
    )