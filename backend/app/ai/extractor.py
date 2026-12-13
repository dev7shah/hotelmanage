import re
from typing import Literal, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.models import GuestNoteType, TaskType

ExtractedTaskType = Literal[
    "amenity_delivery",
    "stayover_cleaning",
    "other_housekeeping",
]

MAX_AUTO_APPLY_QUANTITY = 10
MAX_DB_QUANTITY = 50
SMALL_NUMBER_WORDS = {
    word: value
    for value, word in enumerate("one two three four five six seven eight nine ten".split(), 1)
}
REQUEST_PREFIX = re.compile(
    r"^(?:(?:please|deliver|bring|get|need|"
    r"(?:can|could) (?:i|we|you) (?:have|get|bring|deliver))\s+)+"
)
TODAY = re.compile(r"\b(?:today|this day|hoy)\b")
WHOLE_STAY = re.compile(
    r"\b(?:(?:whole|entire|full) stay|"
    r"(?:rest|remainder) of (?:my|our|the|this) stay|"
    r"(?:for|throughout) (?:my|our|the|this) stay|"
    r"(?:toda|el resto de) (?:mi|nuestra|la) estancia)\b"
)


class ExtractedTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: ExtractedTaskType
    description: str = Field(min_length=1, max_length=255)
    quantity: int | None = None
    source_excerpt: str = Field(min_length=1, max_length=200)


class ExtractedNote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: GuestNoteType
    content: str = Field(min_length=1, max_length=500)
    duration: Literal["today", "stay"] | None = None
    source_excerpt: str = Field(min_length=1, max_length=200)


class AIExtractionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tasks: list[ExtractedTask] = Field(default_factory=list)
    notes: list[ExtractedNote] = Field(default_factory=list)
    needs_review: bool = False
    review_reason: str | None = None


class ExtractionError(Exception):
    """Base error for failed AI extraction that preserves sanitized diagnostics."""


class ExtractionTimeoutError(ExtractionError):
    pass


class ExtractionProviderError(ExtractionError):
    pass


class ExtractionValidationError(ExtractionError):
    def __init__(self, message: str, candidate_payload: dict | None = None) -> None:
        super().__init__(message)
        self.candidate_payload = candidate_payload


class ExtractorProtocol(Protocol):
    def extract(self, message: str) -> AIExtractionResult: ...


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


def _item_quantity(word: str) -> int | None:
    return int(word) if word.isdecimal() else SMALL_NUMBER_WORDS.get(word)


def _amenity_phrase(text: str) -> tuple[str, int | None]:
    phrase = REQUEST_PREFIX.sub("", _normalize_text(text).rstrip(" .,!?:;"))
    first_word, _, item = phrase.partition(" ")
    quantity = _item_quantity(first_word)
    return (item, quantity) if quantity is not None else (phrase, None)


def _matches_task_evidence(task: ExtractedTask) -> bool:
    if task.type != TaskType.AMENITY_DELIVERY:
        description = _normalize_text(task.description).rstrip(" .,!?:;").removeprefix("please ")
        excerpt = _normalize_text(task.source_excerpt).rstrip(" .,!?:;").removeprefix("please ")
        return bool(description) and description == excerpt and task.quantity is None

    requested_item, requested_quantity = _amenity_phrase(task.source_excerpt)
    proposed_item, written_quantity = _amenity_phrase(task.description)
    if not requested_item or proposed_item != requested_item or requested_quantity != task.quantity:
        return False
    if written_quantity is not None and written_quantity != requested_quantity:
        return False
    # Multiple numbers in the supporting phrase may describe a range or a different item.
    return requested_quantity is None or not any(
        _item_quantity(word) is not None for word in re.findall(r"\b\w+\b", requested_item)
    )


def _matches_note_evidence(note: ExtractedNote) -> bool:
    content = _normalize_text(note.content).rstrip(" .,!?:;").removeprefix("please ")
    excerpt = _normalize_text(note.source_excerpt).rstrip(" .,!?:;").removeprefix("please ")
    if note.type == GuestNoteType.SKIP_CLEANING:
        content = content.replace("skip routine cleaning", "skip cleaning")
        excerpt = excerpt.replace("skip routine cleaning", "skip cleaning")
    if not content or content != excerpt:
        return False

    today = bool(TODAY.search(excerpt))
    whole_stay = bool(WHOLE_STAY.search(excerpt))
    return (today, whole_stay) == (note.duration == "today", note.duration == "stay")


def validate_and_normalize_extraction(
    raw_message: str,
    result: AIExtractionResult,
) -> AIExtractionResult:
    """Apply deterministic grounding, quantity, and safety checks to model output."""
    normalized_message = _normalize_text(raw_message)
    candidate_dict = result.model_dump(mode="json")

    for task in result.tasks:
        if task.type == TaskType.TURNOVER_CLEANING:
            raise ExtractionValidationError(
                "AI output attempted unauthorized turnover task creation",
                candidate_payload=candidate_dict,
            )
        if task.quantity is not None and (task.quantity < 1 or task.quantity > MAX_DB_QUANTITY):
            raise ExtractionValidationError(
                "Extracted quantity is outside valid bounds (1..50)",
                candidate_payload=candidate_dict,
            )

    for item in [*result.tasks, *result.notes]:
        excerpt = _normalize_text(item.source_excerpt)
        if not excerpt or not re.search(rf"(?<!\w){re.escape(excerpt)}(?!\w)", normalized_message):
            return result.model_copy(
                update={
                    "needs_review": True,
                    "review_reason": "An extracted item has no matching quote in the guest message",
                }
            )

    if not all(_matches_task_evidence(task) for task in result.tasks) or not all(
        _matches_note_evidence(note) for note in result.notes
    ):
        return result.model_copy(
            update={
                "needs_review": True,
                "review_reason": (
                    "An extracted item, quantity, or duration does not match the quoted request"
                ),
            }
        )

    # Quantities > 10 require human confirmation even when within DB ceiling (50)
    high_qty = any(
        task.quantity is not None and task.quantity > MAX_AUTO_APPLY_QUANTITY
        for task in result.tasks
    )
    if high_qty and not result.needs_review:
        return result.model_copy(
            update={
                "needs_review": True,
                "review_reason": (
                    f"Requested quantity exceeds {MAX_AUTO_APPLY_QUANTITY}; "
                    "staff confirmation required"
                ),
            }
        )

    if not result.needs_review and len(result.tasks) == 0 and len(result.notes) == 0:
        return result.model_copy(
            update={
                "needs_review": True,
                "review_reason": "No actionable housekeeping tasks or preferences identified",
            }
        )

    if result.needs_review and not result.review_reason:
        return result.model_copy(update={"review_reason": "Flagged for human review"})

    return result


class GeminiExtractor:
    """Structured extraction adapter using the official Google GenAI SDK."""

    def __init__(self, api_key: str, model: str, timeout_seconds: float = 10.0) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds

    def extract(self, message: str) -> AIExtractionResult:
        if not self.api_key.strip():
            raise ExtractionProviderError("AI extraction provider is not configured")

        timeout_ms = max(1000, int(self.timeout_seconds * 1000))
        client = genai.Client(
            api_key=self.api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )

        try:
            response = client.models.generate_content(
                model=self.model,
                contents=build_user_prompt(message),
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.0,
                    response_mime_type="application/json",
                    response_schema=AIExtractionResult,
                ),
            )
        except TimeoutError as exc:
            raise ExtractionTimeoutError("AI extraction timed out") from exc
        except genai_errors.APIError as exc:
            msg = str(exc).lower()
            if "timeout" in msg or "timed out" in msg or "deadline" in msg:
                raise ExtractionTimeoutError("AI extraction timed out") from exc
            raise ExtractionProviderError("AI extraction service temporarily unavailable") from exc
        except Exception as exc:
            msg = str(exc).lower()
            if "timeout" in msg or "timed out" in msg:
                raise ExtractionTimeoutError("AI extraction timed out") from exc
            raise ExtractionProviderError("AI extraction service unavailable") from exc

        parsed = response.parsed
        if isinstance(parsed, AIExtractionResult):
            return parsed

        if isinstance(parsed, dict):
            try:
                return AIExtractionResult.model_validate(parsed)
            except ValidationError as exc:
                raise ExtractionValidationError("AI output failed schema validation") from exc

        raw_text = getattr(response, "text", None)
        if not raw_text:
            raise ExtractionValidationError("AI provider returned an empty response")

        try:
            return AIExtractionResult.model_validate_json(raw_text)
        except ValidationError as exc:
            raise ExtractionValidationError("AI provider returned malformed JSON") from exc
