import os

from langchain_openai import ChatOpenAI
from pydantic import SecretStr


NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"


def get_llm() -> ChatOpenAI:
    """Use NVIDIA when its key is set, otherwise OpenRouter."""
    options = {
        "temperature": float(os.getenv("LLM_TEMPERATURE", "0.4")),
        "max_tokens": int(os.getenv("LLM_MAX_TOKENS", "2000")),
        "timeout": 60,
    }

    nvidia_key = os.getenv("NVIDIA_API_KEY") or os.getenv("NVIDIA_API")
    if nvidia_key:
        return ChatOpenAI(
            model=os.getenv("NVIDIA_MODEL") or "nvidia/nemotron-3.5-super-vl-120b-a12b",
            api_key=SecretStr(nvidia_key),
            base_url=NVIDIA_BASE_URL,
            # Reasoning output is slow and can use up max_tokens before the JSON starts.
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            **options,
        )

    openrouter_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")
    if openrouter_key:
        return ChatOpenAI(
            model=os.getenv("OPENROUTER_MODEL") or "openai/gpt-4o-mini",
            api_key=SecretStr(openrouter_key),
            base_url=OPENROUTER_BASE_URL,
            **options,
        )

    raise ValueError("Set NVIDIA_API_KEY (or OPENROUTER_API_KEY) to generate emails.")
