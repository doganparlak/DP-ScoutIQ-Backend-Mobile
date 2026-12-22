"""Shared PRO client. Keep the existing environment key for deployed configurations."""
from api_module.chat_model import LUNA_6, create_chat_model
import os



PRO_LLM = create_chat_model(
    model=os.getenv("OPENAI_CHAT_MODEL", LUNA_6),
    api_key=os.environ["OPENAI_API_KEY"],
    reasoning_effort="low",
)
