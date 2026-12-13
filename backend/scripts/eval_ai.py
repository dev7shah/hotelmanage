"""Manual live evaluation runner for Gemini structured extraction against tests/eval_dataset.json.

Usage:
    GEMINI_API_KEY=... uv run python -m scripts.eval_ai
"""

import json
import sys
from pathlib import Path

from app.ai.extractor import (
    ExtractionError,
    GeminiExtractor,
    validate_and_normalize_extraction,
)
from app.config import get_settings


def main() -> int:
    settings = get_settings()
    if not settings.gemini_api_key.strip():
        print("GEMINI_API_KEY is not configured; skipping live Gemini evaluation.")
        return 1

    dataset_path = Path(__file__).resolve().parent.parent / "tests" / "eval_dataset.json"
    cases = json.loads(dataset_path.read_text(encoding="utf-8"))
    extractor = GeminiExtractor(
        api_key=settings.gemini_api_key,
        model=settings.gemini_model,
        timeout_seconds=settings.llm_timeout_seconds,
    )

    passed = 0
    for case in cases:
        msg = case["message"]
        try:
            raw = extractor.extract(msg)
            validated = validate_and_normalize_extraction(msg, raw)
            ok = validated.needs_review == case["expect_needs_review"]
            if ok and not validated.needs_review:
                if len(validated.tasks) < case.get("expect_min_tasks", 0):
                    ok = False
                if len(validated.notes) < case.get("expect_min_notes", 0):
                    ok = False
                if "expect_task_quantities" in case:
                    actual_qtys = [t.quantity for t in validated.tasks]
                    if actual_qtys != case["expect_task_quantities"]:
                        ok = False
            status = "PASS" if ok else "FAIL"
            if ok:
                passed += 1
            print(
                f"[{status}] {case['id']} -> needs_review={validated.needs_review}, "
                f"tasks={len(validated.tasks)}, notes={len(validated.notes)}, "
                f"reason={validated.review_reason}"
            )
        except ExtractionError as exc:
            print(f"[ERROR] {case['id']} -> {exc}")

    print(f"\nLive Gemini eval summary: {passed}/{len(cases)} cases passed")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    sys.exit(main())
