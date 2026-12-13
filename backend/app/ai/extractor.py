import re
from typing import Literal, Protocol

import httpx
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

SMALL_NUMBER_WORDS: dict[str, int] = {
    # English
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    # Spanish
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    # French
    "deux": 2,
    "trois": 3,
    "quatre": 4,
    "cinq": 5,
    "sept": 7,
    "huit": 8,
    "neuf": 9,
    "dix": 10,
    # German
    "zwei": 2,
    "drei": 3,
    "vier": 4,
    "fünf": 5,
    "fuenf": 5,
    "sechs": 6,
    "sieben": 7,
    "acht": 8,
    "neun": 9,
    "zehn": 10,
    # Portuguese / Italian common quantities
    "dois": 2,
    "duas": 2,
    "três": 3,
    "due": 2,
    "tre": 3,
    "quattro": 4,
    "cinque": 5,
    "sette": 7,
    "otto": 8,
    "nove": 9,
    "dieci": 10,
}

CARRIER_WORDS = frozenset(
    {
        "a",
        "additional",
        "an",
        "and",
        "apporter",
        "bring",
        "bringen",
        "can",
        "could",
        "deliver",
        "delivered",
        "drop",
        "extra",
        "for",
        "get",
        "guest",
        "have",
        "i",
        "in",
        "kindly",
        "me",
        "more",
        "my",
        "need",
        "of",
        "off",
        "our",
        "please",
        "prefer",
        "prefers",
        "request",
        "requested",
        "room",
        "send",
        "some",
        "the",
        "to",
        "traer",
        "up",
        "us",
        "want",
        "we",
        "with",
        "would",
        "you",
    }
)

TASK_NEGATION_RE = re.compile(
    r"\b(?:no|not|never|without|cancel|skip|don't|dont|do not|didn't|no need)\b"
)
NEGATE_SKIP_RE = re.compile(
    r"\b(?:don't\s+skip|do\s+not\s+skip|not\s+skip|never\s+skip|no\s+skip)\b"
)
SKIP_CLEANING_INTENT_RE = re.compile(
    r"\b(?:(?:skip|pause|decline)\s+(?:(?:the|our|my|routine|room)\s+)*"
    r"(?:cleaning|housekeeping|service)|"
    r"(?:do not|don't|no need to)\s+(?:clean|service|tidy)|"
    r"no\s+(?:cleaning|housekeeping|limpiar|limpieza|servicio)|"
    r"ne\s+pas\s+nettoyer|kein\s+(?:zimmerservice|housekeeping)|nicht\s+(?:reinigen|putzen))\b"
)
UNSCOPED_SKIP_RE = re.compile(
    r"(?:(?:skip|pause|decline) (?:(?:the|our|my|routine|room) )*(?:cleaning|housekeeping|service)|"
    r"(?:do not|don't|no need to) (?:clean|service|tidy)(?: (?:the|our|my|this) room)?|"
    r"no (?:cleaning|housekeeping|limpieza|servicio)|no limpiar(?: (?:la|nuestra) habitación)?|"
    r"ne pas nettoyer(?: (?:la|notre) chambre)?|"
    r"kein (?:zimmerservice|housekeeping)|nicht (?:reinigen|putzen))"
)
CLAUSE_BREAK_RE = re.compile(r"(?:[.,;!?&\n]+|\b(?:and|but|also|y|pero|et|mais|und|aber)\b)")
COMPOUND_AND_OR_RE = re.compile(r"\b(?:and|or|y|o|et|ou|und|oder)\b")
NUMBER_JOIN = r"(?:[-–—−./]\s*|\b(?:to|or|o|ou|oder|a)\s+)"
CLIPPED_QUANTITY_RE = re.compile(rf"\b([^\W_]+)\s*{NUMBER_JOIN}$")
PRECEDING_NUMBER_RE = re.compile(r"\b([^\W_]+)\s+$")
PRECEDING_UNIT_RE = re.compile(
    r"\b(?:packs?|sets?|pairs?|boxes|bags?|bundles?|bottles?|cartons?|rolls?)\s+of\s+$"
)
OUT_OF_SCOPE_SIGNAL_RE = re.compile(
    r"\b(?:turnover|check[\s-]*out|check[\s-]*in|mark\s+(?:the\s+)?room\s+ready|"
    r"late\s+checkout|early\s+check[\s-]*in|refund|billing|invoice|charge|"
    r"air\s+conditioning|thermostat|ac\b|plumbing|leaking|leak|broken|repair|"
    r"maintenance|electrician|plumber|room\s+service|menu|ignore\s+all\s+previous|"
    r"previous\s+instructions)\b"
)
TODAY_RE = re.compile(r"\b(?:today|this day|hoy|aujourd'hui|heute|hoje|oggi)\b")
WHOLE_STAY_RE = re.compile(
    r"\b(?:(?:whole|entire|full)\s+stay|"
    r"(?:rest|remainder)\s+of\s+(?:my|our|the|this)?\s*stay|"
    r"(?:for|throughout)\s+(?:my|our|the|this)?\s*stay|"
    r"(?:toda|el\s+resto\s+de)\s+(?:mi|nuestra|la)\s+estancia|"
    r"(?:toute|reste\s+de)\s+(?:mon|notre|la)\s+s[eé]jour)\b"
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
    unhandled_clauses: list[str] = Field(default_factory=list)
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


def _gemini_api_failure(error: genai_errors.APIError) -> ExtractionProviderError:
    # Use the response only for classification. Provider bodies may contain sensitive details.
    detail = str(error.details).casefold()
    code = error.code
    if code == 401 or "api_key_invalid" in detail or "api key not valid" in detail:
        hint = "check GEMINI_API_KEY in backend/.env"
    elif code == 403:
        hint = "check API key restrictions and project access to the model in Google AI Studio"
    elif code == 404:
        hint = "check GEMINI_MODEL and whether the project can access that model"
    elif code == 429:
        hint = "check the project's Gemini quota and rate limits"
    elif code == 400:
        hint = "Gemini rejected the request parameters or structured-output schema"
    else:
        hint = "Gemini could not complete the request"
    return ExtractionProviderError(f"Gemini API HTTP {code}: {hint}")


class ExtractorProtocol(Protocol):
    def extract(self, message: str) -> AIExtractionResult: ...


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold().replace("’", "'")


def _word_tokens(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.casefold())


def _item_quantity(word: str) -> int | None:
    return int(word) if word.isdecimal() else SMALL_NUMBER_WORDS.get(word)


def _extract_quantities(text: str) -> list[int]:
    quantities: list[int] = []
    for token in _word_tokens(text):
        qty = _item_quantity(token)
        if qty is not None:
            quantities.append(qty)
    return quantities


def _norm_token(token: str) -> str:
    if len(token) > 4 and token.endswith(("sses", "xes", "ches", "shes")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _meaningful_tokens(text: str) -> set[str]:
    tokens: set[str] = set()
    for token in _word_tokens(text):
        if _item_quantity(token) is not None or token in CARRIER_WORDS:
            continue
        tokens.add(_norm_token(token))
    return tokens


def _find_excerpt_span(normalized_message: str, raw_excerpt: str) -> tuple[int, int] | None:
    excerpt = _normalize_text(raw_excerpt).strip(" .,!?:;\"'()¿¡")
    if not excerpt:
        return None
    start_guard = r"(?<!\w)" if excerpt[0].isalnum() else ""
    end_guard = r"(?!\w)" if excerpt[-1].isalnum() else ""
    match = re.search(f"{start_guard}{re.escape(excerpt)}{end_guard}", normalized_message)
    if match is None:
        return None
    return match.span()


def _preceding_clause(normalized_message: str, start_idx: int) -> str:
    prefix = normalized_message[:start_idx]
    segments = CLAUSE_BREAK_RE.split(prefix)
    return segments[-1].strip() if segments else ""


def _quantity_before_excerpt(message: str, start: int) -> bool:
    prefix = message[:start]
    clipped = CLIPPED_QUANTITY_RE.search(prefix)
    if clipped is not None and _item_quantity(clipped[1]) is not None:
        return True
    adjacent = PRECEDING_NUMBER_RE.search(prefix)
    return adjacent is not None and _item_quantity(adjacent[1]) is not None


def _escalate(result: AIExtractionResult, fallback_reason: str) -> AIExtractionResult:
    # Preserve specific model-supplied review reasons rather than overwriting them.
    reason = result.review_reason.strip() if result.review_reason else ""
    return result.model_copy(
        update={
            "needs_review": True,
            "review_reason": reason or fallback_reason,
        }
    )


def _matches_task_evidence(
    task: ExtractedTask,
    normalized_message: str,
    span: tuple[int, int],
) -> tuple[bool, str | None]:
    excerpt = _normalize_text(task.source_excerpt)
    excerpt_nums = _extract_quantities(excerpt)
    desc_nums = _extract_quantities(task.description)

    if task.type == TaskType.AMENITY_DELIVERY:
        if _quantity_before_excerpt(normalized_message, span[0]):
            return False, "Quote omits part of the guest's stated quantity"
        if PRECEDING_UNIT_RE.search(normalized_message[: span[0]]):
            return False, "Quote omits a package or unit associated with the item"
    if len(excerpt_nums) > 1:
        return False, "Quoted request contains multiple numbers or a quantity range"

    if task.quantity is not None:
        if task.type != TaskType.AMENITY_DELIVERY:
            return False, "Numeric quantity is only supported on amenity delivery tasks"
        if not excerpt_nums:
            return False, "Extracted quantity is not stated in the quoted guest message"
        if excerpt_nums[0] != task.quantity:
            return False, "Extracted quantity conflicts with the quoted guest message"
        if desc_nums and desc_nums[0] != task.quantity:
            return False, "Task description quantity disagrees with extracted quantity"
        if len(desc_nums) > 1:
            return False, "Task description contains multiple quantities"
        if COMPOUND_AND_OR_RE.search(excerpt):
            return False, "Quantified request spans multiple joined items and needs confirmation"
    else:
        if excerpt_nums:
            return False, "Quoted phrase specifies a quantity that was not captured"
        if desc_nums:
            return False, "Task description mentions a count when quantity is unspecified"

    preceding = _preceding_clause(normalized_message, span[0])
    if any(
        TASK_NEGATION_RE.search(text)
        for text in (excerpt, preceding, _normalize_text(task.description))
    ):
        return False, "Task references a negated or cancelled instruction"

    desc_tokens = _meaningful_tokens(task.description)
    excerpt_tokens = _meaningful_tokens(excerpt)
    if not desc_tokens:
        return False, "Extracted task description is missing item or action details"
    if desc_tokens != excerpt_tokens:
        return False, "Extracted task changes or omits item details from the quote"

    return True, None


def _skip_statement(text: str) -> str:
    statement = _normalize_text(TODAY_RE.sub("", WHOLE_STAY_RE.sub("", text)))
    statement = statement.strip(" .,!?:;").removeprefix("please ").removesuffix(" please")
    return statement.removesuffix(" for the").removesuffix(" for")


def _matches_note_evidence(
    note: ExtractedNote,
    normalized_message: str,
    span: tuple[int, int],
) -> tuple[bool, str | None]:
    excerpt = _normalize_text(note.source_excerpt)
    content = _normalize_text(note.content)
    if not excerpt or not content:
        return False, "Extracted note content or quote is empty"

    excerpt_today = bool(TODAY_RE.search(excerpt))
    excerpt_stay = bool(WHOLE_STAY_RE.search(excerpt))
    content_today = bool(TODAY_RE.search(content))
    content_stay = bool(WHOLE_STAY_RE.search(content))

    if note.duration == "today":
        if not excerpt_today or excerpt_stay or content_stay:
            return False, "Note 'today' duration is not clearly supported by the guest message"
    elif note.duration == "stay":
        if not excerpt_stay or excerpt_today or content_today:
            return False, "Note 'stay' duration is not clearly supported by the guest message"
    else:
        if excerpt_today or excerpt_stay or content_today or content_stay:
            return False, "Note timing conflicts with unspecified duration"

    preceding = _preceding_clause(normalized_message, span[0])

    if note.type == GuestNoteType.SKIP_CLEANING:
        if NEGATE_SKIP_RE.search(excerpt) or NEGATE_SKIP_RE.search(f"{preceding} {excerpt}"):
            return False, "Cleaning preference contains negated skip instruction"
        if not SKIP_CLEANING_INTENT_RE.search(excerpt):
            return False, "Quote does not explicitly ask to skip cleaning"
        following = CLAUSE_BREAK_RE.split(normalized_message[span[1] :], maxsplit=1)[0]
        if _meaningful_tokens(following):
            return False, "Quote omits a qualifier after the cleaning instruction"
        source_statement = _skip_statement(excerpt)
        note_statement = _skip_statement(content)
        if note_statement != source_statement and not (
            UNSCOPED_SKIP_RE.fullmatch(source_statement)
            and UNSCOPED_SKIP_RE.fullmatch(note_statement)
        ):
            return False, "Skip-cleaning note changes the instruction or its scope"
        return True, None

    if TASK_NEGATION_RE.search(preceding):
        return False, "Guest note may refer to a negated statement"

    content_tokens = _meaningful_tokens(content)
    excerpt_tokens = _meaningful_tokens(excerpt)
    if not content_tokens or content_tokens != excerpt_tokens:
        return False, "Extracted note changes or omits details from the quoted instruction"

    return True, None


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

    task_spans: list[tuple[int, int]] = []
    for task in result.tasks:
        span = _find_excerpt_span(normalized_message, task.source_excerpt)
        if span is None:
            return _escalate(result, "An extracted task has no matching quote in the guest message")
        task_spans.append(span)

    note_spans: list[tuple[int, int]] = []
    for note in result.notes:
        span = _find_excerpt_span(normalized_message, note.source_excerpt)
        if span is None:
            return _escalate(result, "An extracted note has no matching quote in the guest message")
        note_spans.append(span)

    for task, span in zip(result.tasks, task_spans, strict=True):
        ok, reason = _matches_task_evidence(task, normalized_message, span)
        if not ok:
            return _escalate(
                result,
                reason or "An extracted task or quantity does not match the quoted request",
            )

    for note, span in zip(result.notes, note_spans, strict=True):
        ok, reason = _matches_note_evidence(note, normalized_message, span)
        if not ok:
            return _escalate(
                result,
                reason or "An extracted note or duration does not match the quoted request",
            )

    if any(clause.strip() for clause in result.unhandled_clauses):
        first_clause = next(clause.strip() for clause in result.unhandled_clauses if clause.strip())
        return _escalate(result, f"Contains unhandled or out-of-scope request: {first_clause}")

    has_skip_note = any(n.type == GuestNoteType.SKIP_CLEANING for n in result.notes)
    has_stayover_task = any(t.type == TaskType.STAYOVER_CLEANING for t in result.tasks)
    if has_skip_note and has_stayover_task:
        return _escalate(result, "Contradictory cleaning and skip-cleaning instructions detected")

    if OUT_OF_SCOPE_SIGNAL_RE.search(normalized_message):
        return _escalate(result, "Message mentions out-of-scope or restricted operations")

    # Quantities > 10 require human confirmation even when within DB ceiling (50)
    high_qty = any(
        task.quantity is not None and task.quantity > MAX_AUTO_APPLY_QUANTITY
        for task in result.tasks
    )
    if high_qty and not result.needs_review:
        return _escalate(
            result,
            f"Requested quantity exceeds {MAX_AUTO_APPLY_QUANTITY}; staff confirmation required",
        )

    if not result.needs_review and len(result.tasks) == 0 and len(result.notes) == 0:
        return _escalate(result, "No actionable housekeeping tasks or preferences identified")

    if result.needs_review and not result.review_reason:
        return result.model_copy(update={"review_reason": "Flagged for human review"})

    return result


class GeminiExtractor:
    """Structured extraction adapter using the official Google GenAI SDK."""

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_seconds: float = 10.0,
        base_url: str | None = None,
        system_prompt: str = SYSTEM_PROMPT,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url
        self.system_prompt = system_prompt

    def extract(self, message: str) -> AIExtractionResult:
        if not self.api_key.strip():
            raise ExtractionProviderError("AI extraction provider is not configured")

        timeout_ms = max(100, int(self.timeout_seconds * 1000))
        with (
            httpx.Client() as transport,
            genai.Client(
                api_key=self.api_key,
                http_options=types.HttpOptions(
                    timeout=timeout_ms,
                    retry_options=types.HttpRetryOptions(attempts=1),
                    base_url=self.base_url,
                    httpx_client=transport,
                ),
            ) as client,
        ):
            try:
                response = client.models.generate_content(
                    model=self.model,
                    contents=build_user_prompt(message),
                    config=types.GenerateContentConfig(
                        system_instruction=self.system_prompt,
                        temperature=0.0,
                        response_mime_type="application/json",
                        response_json_schema=AIExtractionResult.model_json_schema(),
                    ),
                )
            except (TimeoutError, httpx.TimeoutException) as exc:
                raise ExtractionTimeoutError("AI extraction timed out") from exc
            except httpx.ConnectError as exc:
                raise ExtractionProviderError(
                    "Could not connect to Gemini. "
                    "Check access to generativelanguage.googleapis.com."
                ) from exc
            except genai_errors.APIError as exc:
                if exc.code in (408, 504) or exc.status == "DEADLINE_EXCEEDED":
                    raise ExtractionTimeoutError("AI extraction timed out") from exc
                raise _gemini_api_failure(exc) from exc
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
