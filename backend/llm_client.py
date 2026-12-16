import logging
from functools import lru_cache
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_not_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from backend.config import settings

logger = logging.getLogger("omnicontext.llm")


class ConfigurationError(RuntimeError):
    """Raised immediately when API credentials are missing or invalid."""


@lru_cache(maxsize=4)
def _build_llm(model_name: str, temperature: float) -> ChatGroq:
    key = (settings.groq_api_key or "").strip()
    if not key or key == "your_groq_api_key_here":
        raise ConfigurationError(
            "GROQ_API_KEY is not configured. Copy .env.example to .env and set a valid Groq API key."
        )
    return ChatGroq(
        api_key=key,
        model=model_name,
        temperature=temperature,
        max_retries=1,
    )


@retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=1.5, min=2, max=16),
    retry=retry_if_not_exception_type((ConfigurationError, ValueError)),
    before_sleep=before_sleep_log(logger, logging.WARNING),
    reraise=True,
)
def invoke_llm(
    system_prompt: str,
    user_prompt: str,
    use_fast_model: bool = False,
    temperature: float = 0.0,
) -> str:
    """Thread-safe Groq invocation with exponential backoff for transient rate limits."""
    model = settings.groq_fast_model if use_fast_model else settings.groq_reasoning_model
    llm = _build_llm(model, temperature)
    response = llm.invoke(
        [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ]
    )
    return str(response.content).strip()
