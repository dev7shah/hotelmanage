import asyncio
import re
from urllib.parse import quote

import httpx

from app.ai.extractor import (
    AIExtractionResult,
    ExtractionProviderError,
    ExtractionTimeoutError,
    ExtractionValidationError,
    strict_extraction_schema,
)
from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.config import Settings

CLOUDFLARE_ACCOUNTS_URL = "https://api.cloudflare.com/client/v4/accounts"
CLOUDFLARE_EXTRACTION_SCHEMA = strict_extraction_schema()
CLOUDFLARE_DEADLINE_SECONDS = 25
REQUEST_PARAMETERS = {
    "temperature": 0,
    "max_tokens": 1024,
    "response_format": {
        "type": "json_schema",
        "json_schema": CLOUDFLARE_EXTRACTION_SCHEMA,
    },
}


class CloudflareExtractor:
    def __init__(self, settings: Settings, system_prompt: str = SYSTEM_PROMPT) -> None:
        self.account_id = settings.cloudflare_account_id.strip()
        self.api_token = settings.cloudflare_api_token.get_secret_value().strip()
        self.model = settings.cloudflare_model.strip()
        self.timeout_seconds = settings.llm_timeout_seconds
        self.system_prompt = system_prompt
        model_path = quote(self.model, safe="@/")
        self.url = f"{CLOUDFLARE_ACCOUNTS_URL}/{self.account_id}/ai/run/{model_path}"

    @property
    def inference_config(self) -> dict:
        return {
            "url": self.url,
            "phase_timeout_seconds": self.timeout_seconds,
            "deadline_seconds": CLOUDFLARE_DEADLINE_SECONDS,
            "parameters": REQUEST_PARAMETERS,
        }

    async def _request(self, message: str) -> httpx.Response:
        async with (
            asyncio.timeout(CLOUDFLARE_DEADLINE_SECONDS),
            httpx.AsyncClient(timeout=self.timeout_seconds) as client,
        ):
            return await client.post(
                self.url,
                headers={"Authorization": f"Bearer {self.api_token}"},
                json={
                    **REQUEST_PARAMETERS,
                    "messages": [
                        {"role": "system", "content": self.system_prompt},
                        {"role": "user", "content": build_user_prompt(message)},
                    ],
                },
            )

    def extract(self, message: str) -> AIExtractionResult:
        if not self.api_token:
            raise ExtractionProviderError("Set CLOUDFLARE_API_TOKEN in backend/.env")
        if not re.fullmatch(r"[0-9a-fA-F]{32}", self.account_id):
            raise ExtractionProviderError(
                "Set CLOUDFLARE_ACCOUNT_ID to your 32-character account ID"
            )

        try:
            response = asyncio.run(self._request(message))
        except (TimeoutError, httpx.TimeoutException):
            raise ExtractionTimeoutError("Cloudflare extraction timed out") from None
        except (httpx.RequestError, ImportError):
            raise ExtractionProviderError("Could not connect to Cloudflare Workers AI") from None

        if not response.is_success:
            hint = {
                400: "check the model and JSON schema",
                401: "check CLOUDFLARE_API_TOKEN",
                403: "check the token's Workers AI permissions and account scope",
                404: "check CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_MODEL",
                429: "check the Workers AI daily quota and rate limits",
            }.get(response.status_code, "Cloudflare could not complete the request")
            raise ExtractionProviderError(f"Cloudflare API HTTP {response.status_code}: {hint}")

        try:
            envelope = response.json()
            if envelope["success"] is not True:
                raise ExtractionProviderError("Cloudflare could not complete the request")
            content = envelope["result"]["response"]
            result = (
                AIExtractionResult.model_validate_json(content)
                if isinstance(content, str)
                else AIExtractionResult.model_validate(content)
            )
            if result.model_fields_set != set(CLOUDFLARE_EXTRACTION_SCHEMA["required"]):
                raise ValueError("incomplete response")
            return result
        except (ValueError, KeyError, TypeError):
            raise ExtractionValidationError(
                "Cloudflare returned invalid or incomplete JSON"
            ) from None
