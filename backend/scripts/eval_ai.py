"""Evaluate or tune the housekeeping prompt against fixed reference outputs."""

import argparse
import hashlib
import json
import re
import sqlite3
import time
from collections.abc import Callable
from contextlib import ExitStack, closing
from pathlib import Path

from app.ai.cloudflare import CloudflareExtractor
from app.ai.extractor import (
    AIExtractionResult,
    ExtractionProviderError,
    ExtractionTimeoutError,
    ExtractionValidationError,
    ExtractorProtocol,
    validate_and_normalize_extraction,
)
from app.ai.prompts import SYSTEM_PROMPT, build_user_prompt
from app.config import get_settings

DATASET_PATH = Path(__file__).resolve().parents[1] / "tests" / "eval_dataset.json"
DISPLAY_WORDS = {"deliver", "extra", "please", "routine", "the"}


class MissingRecordingError(Exception):
    """No response was recorded for this exact model, prompt and trial."""


class EvalSamples:
    def __init__(
        self,
        model: str,
        delay_seconds: float,
        cache: sqlite3.Connection | None = None,
        offline: bool = False,
    ) -> None:
        self.model = model
        self.delay_seconds = delay_seconds
        self.cache = cache
        self.offline = offline
        self.last_request: float | None = None
        self.live_calls = 0
        self.replays = 0
        self.last_duration: float | None = None
        self.replayed = False

    def extract(
        self, extractor: ExtractorProtocol, prompt: str, case: dict, trial: int
    ) -> AIExtractionResult:
        key = ""
        if self.cache is not None:
            request = [
                self.model,
                prompt,
                build_user_prompt(case["message"]),
                case["id"],
                trial,
            ]
            key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
            row = self.cache.execute(
                "SELECT response FROM samples WHERE key = ?", (key,)
            ).fetchone()
            if row is not None:
                self.replays += 1
                record = json.loads(row[0])
                self.last_duration = record["seconds"]
                self.replayed = True
                return AIExtractionResult.model_validate(record["extraction"])

        if self.offline:
            raise MissingRecordingError(
                f"No saved response for {case['id']} (trial {trial + 1}). "
                "Run it with the same model and prompt using --cache first."
            )

        if self.last_request is not None and self.delay_seconds:
            remaining = self.delay_seconds - (time.monotonic() - self.last_request)
            if remaining > 0:
                time.sleep(remaining)
        self.last_request = time.monotonic()
        self.live_calls += 1
        self.replayed = False
        self.last_duration = None
        response = extractor.extract(case["message"])
        self.last_duration = time.monotonic() - self.last_request
        if self.cache is not None:
            # Save before scoring so updated validation can be tested with the raw candidate.
            with self.cache:
                self.cache.execute(
                    "INSERT OR IGNORE INTO samples (key, response) VALUES (?, ?)",
                    (
                        key,
                        json.dumps(
                            {
                                "seconds": self.last_duration,
                                "extraction": response.model_dump(mode="json"),
                            }
                        ),
                    ),
                )
        return response


def _detail_words(value: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", value.casefold())) - DISPLAY_WORDS


def matches_expected(actual: AIExtractionResult, expected: AIExtractionResult) -> bool:
    if actual.needs_review != expected.needs_review:
        return False
    if expected.needs_review:
        # Suggestions can remain visible to staff. The service applies none of them.
        return bool(actual.review_reason)

    unmatched_tasks = list(actual.tasks)
    for task in expected.tasks:
        for index, actual_task in enumerate(unmatched_tasks):
            if (
                actual_task.type == task.type
                and actual_task.quantity == task.quantity
                and _detail_words(task.description) <= _detail_words(actual_task.description)
            ):
                unmatched_tasks.pop(index)
                break
        else:
            return False

    unmatched_notes = list(actual.notes)
    for note in expected.notes:
        for index, actual_note in enumerate(unmatched_notes):
            if (
                actual_note.type == note.type
                and actual_note.duration == note.duration
                and _detail_words(note.content) <= _detail_words(actual_note.content)
            ):
                unmatched_notes.pop(index)
                break
        else:
            return False

    return not unmatched_tasks and not unmatched_notes


def run_suite(
    extractor: ExtractorProtocol,
    cases: list[dict],
    repeats: int,
    delay_seconds: float = 0.0,
    *,
    samples: EvalSamples | None = None,
    prompt: str = SYSTEM_PROMPT,
) -> list[dict]:
    samples = samples if samples is not None else EvalSamples("", delay_seconds)
    failed = []
    for case in cases:
        expected = AIExtractionResult.model_validate(case["expected"])
        passes = 0
        for trial in range(repeats):
            try:
                result = validate_and_normalize_extraction(
                    case["message"], samples.extract(extractor, prompt, case, trial)
                )
            except ExtractionValidationError as exc:
                print(f"[ERROR] {case['id']} trial {trial + 1}: {exc}")
                break
            source = "replay" if samples.replayed else "live"
            print(f"{case['id']} trial {trial + 1} ({source}, {samples.last_duration:.2f}s)")
            print(f"  Observed {result.model_dump_json()}")
            if matches_expected(result, expected):
                passes += 1
                continue
            print(f"[FAIL] {case['id']} trial {trial + 1}")
            print(f"  Expected {expected.model_dump_json()}")
            break
        if passes == repeats:
            print(f"[PASS] {case['id']} ({passes}/{repeats})")
        else:
            failed.append(case)
    print(f"{len(cases) - len(failed)}/{len(cases)} passed on every trial")
    return failed


def _add_examples(prompt: str, failed_cases: list[dict]) -> str:
    examples = [
        json.dumps(
            {"guest_message": case["message"], "output": case["expected"]}, ensure_ascii=False
        )
        for case in failed_cases
    ]
    return prompt + "\n\nAdditional reference examples:\n" + "\n".join(examples)


def tune_prompt(
    create_extractor: Callable[[str], ExtractorProtocol],
    practice: list[dict],
    holdout: list[dict],
    attempts: int,
    repeats: int,
    delay_seconds: float = 0.0,
    *,
    samples: EvalSamples | None = None,
) -> str | None:
    samples = samples if samples is not None else EvalSamples("", delay_seconds)
    candidate = SYSTEM_PROMPT
    taught: set[str] = set()

    for attempt in range(1, attempts + 1):
        print(f"\nPractice round {attempt}/{attempts}")
        extractor = create_extractor(candidate)
        failed = run_suite(extractor, practice, repeats, samples=samples, prompt=candidate)
        if not failed:
            print("\nHoldout check")
            # The holdout is a final check. Its answers never enter a candidate prompt.
            return (
                None
                if run_suite(extractor, holdout, repeats, samples=samples, prompt=candidate)
                else candidate
            )
        corrections = [case for case in failed if case["id"] not in taught]
        if not corrections:
            print("The current examples did not resolve the remaining failures.")
            break
        candidate = _add_examples(candidate, corrections)
        taught.update(case["id"] for case in corrections)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tune", action="store_true", help="Add reference examples after failures."
    )
    parser.add_argument("--attempts", type=int, default=3, help="Maximum practice rounds.")
    parser.add_argument("--repeats", type=int, help="Required successful trials per case.")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Seconds to pause between API requests to stay within free-tier RPM limits.",
    )
    parser.add_argument("--output-prompt", type=Path, help="Save a candidate that passes holdout.")
    parser.add_argument("--case", action="append", help="Run one case ID. Repeat to select more.")
    parser.add_argument(
        "--cache", type=Path, help="Record and reuse model responses in a local DB."
    )
    parser.add_argument(
        "--offline", action="store_true", help="Require cached responses and make zero API calls."
    )
    args = parser.parse_args()
    repeats = args.repeats if args.repeats is not None else (2 if args.tune else 1)
    if args.attempts < 1 or repeats < 1 or args.delay < 0:
        parser.error("Attempts/repeats must be positive and delay non-negative.")
    if args.output_prompt and not args.tune:
        parser.error("--output-prompt requires --tune.")
    if args.case and args.tune:
        parser.error(
            "--case is for focused evaluations. Tuning uses the full practice and holdout."
        )
    if args.offline and (args.cache is None or not args.cache.is_file()):
        parser.error("--offline requires an existing --cache file.")

    settings = get_settings()
    if not args.offline and not settings.cloudflare_api_token.get_secret_value().strip():
        print("Set CLOUDFLARE_API_TOKEN in the backend environment to run the eval.")
        return 1
    if not args.offline and not settings.cloudflare_account_id.strip():
        print("Set CLOUDFLARE_ACCOUNT_ID in the backend environment to run the eval.")
        return 1

    cases = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    if args.case:
        unknown = set(args.case) - {case["id"] for case in cases}
        if unknown:
            parser.error(f"Unknown case ID(s): {', '.join(sorted(unknown))}")
        cases = [case for case in cases if case["id"] in args.case]

    def create_extractor(prompt: str) -> CloudflareExtractor:
        return CloudflareExtractor(settings, prompt)

    default_extractor = create_extractor(SYSTEM_PROMPT)
    print(f"Evaluating {settings.cloudflare_model} on Cloudflare.")
    with ExitStack() as stack:
        samples = None
        try:
            cache = None
            if args.cache is not None:
                path = args.cache
                location = f"{path.resolve().as_uri()}?mode=ro" if args.offline else path
                cache = stack.enter_context(closing(sqlite3.connect(location, uri=args.offline)))
                if not args.offline:
                    cache.execute(
                        "CREATE TABLE IF NOT EXISTS samples "
                        "(key TEXT PRIMARY KEY, response TEXT NOT NULL)"
                    )
            cache_config = json.dumps(default_extractor.inference_config, sort_keys=True)
            samples = EvalSamples(cache_config, args.delay, cache, args.offline)
            if not args.tune:
                failures = run_suite(default_extractor, cases, repeats, samples=samples)
                return 1 if failures else 0

            practice = [case for case in cases if case["split"] == "practice"]
            holdout = [case for case in cases if case["split"] == "holdout"]
            if not practice or not holdout:
                parser.error("Tuning requires both practice and holdout cases.")
            candidate = tune_prompt(
                create_extractor, practice, holdout, args.attempts, repeats, samples=samples
            )
        except (ExtractionProviderError, ExtractionTimeoutError) as exc:
            print(f"Evaluation stopped on a Cloudflare failure: {exc}")
            return 1
        except MissingRecordingError as exc:
            print(f"Offline evaluation stopped: {exc}")
            return 1
        except sqlite3.Error as exc:
            print(f"Could not use the evaluation cache: {exc}")
            return 1
        finally:
            if samples is not None:
                print(f"Live Cloudflare calls: {samples.live_calls}. Replayed: {samples.replays}.")
    if candidate is None:
        print("No prompt passed all required trials.")
        return 1
    if args.output_prompt:
        args.output_prompt.write_text(candidate + "\n", encoding="utf-8")
        print(f"Validated prompt saved to {args.output_prompt}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
