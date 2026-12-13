from app.ai.extractor import ExtractorProtocol, GeminiExtractor
from app.ai.groq import GroqExtractor
from app.ai.prompts import SYSTEM_PROMPT
from app.config import Settings


def build_extractor(settings: Settings, system_prompt: str = SYSTEM_PROMPT) -> ExtractorProtocol:
    extractor = GroqExtractor if settings.ai_provider == "groq" else GeminiExtractor
    return extractor(
        api_key=settings.ai_api_key,
        model=settings.ai_model,
        timeout_seconds=settings.llm_timeout_seconds,
        system_prompt=system_prompt,
    )
