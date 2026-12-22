"""Mobile chat model defaults and provider-specific request options."""
from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI

LUNA_6 = "gpt-6-luna"


def create_chat_model(*, model: str, **options: Any) -> ChatOpenAI:
    # Luna 6 rejects explicit sampling temperatures, including zero.
    if model == LUNA_6:
        options.pop("temperature", None)
    return ChatOpenAI(model=model, **options)
