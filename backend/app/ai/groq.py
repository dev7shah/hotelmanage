import httpx

from app.ai.extractor import (
    AIExtractionResult,
    ExtractionProviderError,
    ExtractionTimeoutError,
    ExtractionValidationError,
)
from app.ai.prompts import build_user_prompt

GROQ_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


def _require_schema_fields(node: object) -> None:
    """Groq strict mode requires explicit fields. Nullable fields can still contain null."""
    if isinstance(node, dict):
        node.pop("default", None)
        if node.get("type") == "object":
            node["required"] = list(node.get("properties", {}))
            node["additionalProperties"] = False
        for value in node.values():
            _require_schema_fields(value)
    elif isinstance(node, list):
        for value in node:
            _require_schema_fields(value)


GROQ_EXTRACTION_SCHEMA = AIExtractionResult.model_json_schema()
_require_schema_fields(GROQ_EXTRACTION_SCHEMA)


class GroqExtractor:
    def __init__(
        self, api_key: str, model: str, timeout_seconds: float, system_prompt: str
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.system_prompt = system_prompt

    def extract(self, message: str) -> AIExtractionResult:
        if not self.api_key.strip():
            raise ExtractionProviderError("Set GROQ_API_KEY to use Groq extraction")

        try:
            with httpx.Client(timeout=self.timeout_seconds) as client:
                response = client.post(
                    GROQ_COMPLETIONS_URL,
                    headers={"Authorization": f"Bearer {self.api_key.strip()}"},
                    json={
                        "model": self.model,
                        "messages": [
                            {"role": "system", "content": self.system_prompt},
                            {"role": "user", "content": build_user_prompt(message)},
                        ],
                        "temperature": 0,
                        "reasoning_effort": "low",
                        "include_reasoning": False,
                        "max_completion_tokens": 1024,
                        "response_format": {
                            "type": "json_schema",
                            "json_schema": {
                                "name": "housekeeping_extraction",
                                "strict": True,
                                "schema": GROQ_EXTRACTION_SCHEMA,
                            },
                        },
                    },
                )
        except httpx.TimeoutException as exc:
            raise ExtractionTimeoutError("Groq extraction timed out") from exc
        except httpx.RequestError as exc:
            raise ExtractionProviderError("Could not connect to Groq") from exc

        if not response.is_success:
            hint = {
                400: "check the model and structured-output settings",
                401: "check GROQ_API_KEY",
                403: "check model access for this Groq project",
                404: "check GROQ_MODEL",
                429: "check the Groq request and token limits",
            }.get(response.status_code, "Groq could not complete the request")
            raise ExtractionProviderError(f"Groq API HTTP {response.status_code}: {hint}")

        try:
            choice = response.json()["choices"][0]
            content = choice["message"]["content"]
            if choice.get("finish_reason") != "stop":
                raise ValueError("incomplete response")
            return AIExtractionResult.model_validate_json(content)
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ExtractionValidationError("Groq returned invalid or incomplete JSON") from exc
