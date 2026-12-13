import json
import sqlite3
from contextlib import closing, nullcontext
from types import SimpleNamespace

import httpx
import pytest
from google.genai import errors

from app.ai import extractor
from app.ai.extractor import (
    AIExtractionResult,
    ExtractionProviderError,
    GeminiExtractor,
    validate_and_normalize_extraction,
)
from app.config import Settings
from scripts import eval_ai
from scripts.eval_ai import (
    DATASET_PATH,
    EvalSamples,
    MissingRecordingError,
    matches_expected,
    run_suite,
    tune_prompt,
)


def test_reference_outputs_pass_the_production_validator() -> None:
    for case in json.loads(DATASET_PATH.read_text()):
        reference = AIExtractionResult.model_validate(case["expected"])
        validated = validate_and_normalize_extraction(case["message"], reference)
        assert matches_expected(validated, reference), case["id"]


def test_cache_replays_distinct_trials_and_rejects_a_changed_prompt_or_model(tmp_path) -> None:
    case = json.loads(DATASET_PATH.read_text())[0]
    path = tmp_path / "responses.sqlite3"

    class RecordingExtractor:
        def extract(self, message: str) -> AIExtractionResult:
            assert message == case["message"]
            return AIExtractionResult.model_validate(case["expected"])

    class OfflineExtractor:
        def extract(self, message: str) -> AIExtractionResult:
            pytest.fail("Offline evaluation should not call the model")

    with closing(sqlite3.connect(path)) as cache:
        cache.execute("CREATE TABLE samples (key TEXT PRIMARY KEY, response TEXT NOT NULL)")
        recording = EvalSamples("model-a", delay_seconds=0, cache=cache)
        assert not run_suite(RecordingExtractor(), [case], 2, samples=recording)
        assert (recording.live_calls, recording.replays) == (2, 0)

    with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as cache:
        replay = EvalSamples("model-a", delay_seconds=0, cache=cache, offline=True)
        assert not run_suite(OfflineExtractor(), [case], 2, samples=replay)
        assert (replay.live_calls, replay.replays) == (0, 2)
        with pytest.raises(MissingRecordingError):
            run_suite(OfflineExtractor(), [case], 3, samples=replay)
        with pytest.raises(MissingRecordingError):
            run_suite(OfflineExtractor(), [case], 1, samples=replay, prompt="Changed prompt")
        other_model = EvalSamples("model-b", delay_seconds=0, cache=cache, offline=True)
        with pytest.raises(MissingRecordingError):
            run_suite(OfflineExtractor(), [case], 1, samples=other_model)


@pytest.mark.parametrize("provider", ["gemini", "groq"])
def test_cli_records_one_selected_case_then_replays_without_an_api_key(
    monkeypatch, tmp_path, capsys, provider
) -> None:
    case = json.loads(DATASET_PATH.read_text())[0]
    path = tmp_path / "responses.sqlite3"
    settings = Settings(ai_provider=provider, gemini_api_key="test", groq_api_key="test")
    calls = []

    class StubExtractor:
        def extract(self, message: str) -> AIExtractionResult:
            calls.append(message)
            return AIExtractionResult.model_validate(case["expected"])

    monkeypatch.setattr(eval_ai, "build_extractor", lambda settings, prompt: StubExtractor())
    monkeypatch.setattr(eval_ai, "get_settings", lambda: settings)
    argv = ["eval_ai", "--case", case["id"], "--cache", str(path)]
    monkeypatch.setattr("sys.argv", argv)
    assert eval_ai.main() == 0
    assert f"Live {provider.capitalize()} calls: 1. Replayed: 0." in capsys.readouterr().out

    settings.gemini_api_key = ""
    settings.groq_api_key = ""
    monkeypatch.setattr("sys.argv", [*argv, "--offline"])
    assert eval_ai.main() == 0
    assert f"Live {provider.capitalize()} calls: 0. Replayed: 1." in capsys.readouterr().out
    assert calls == [case["message"]]


@pytest.mark.parametrize("holdout_passes", [True, False])
def test_tuning_retries_practice_and_keeps_holdout_out_of_prompt(holdout_passes: bool) -> None:
    cases = {case["id"]: case for case in json.loads(DATASET_PATH.read_text())}
    practice = cases["preserve_packaging"]
    holdout = cases["positive_cleaning_only"]
    prompts = []

    class MockExtractor:
        def __init__(self, prompt: str) -> None:
            self.prompt = prompt

        def extract(self, message: str) -> AIExtractionResult:
            if message == practice["message"]:
                if message in self.prompt:
                    return AIExtractionResult.model_validate(practice["expected"])
                return AIExtractionResult(needs_review=True, review_reason="Unclear unit")
            assert message == holdout["message"]
            assert message not in self.prompt
            if not holdout_passes:
                return AIExtractionResult(needs_review=True, review_reason="Unclear cleaning task")
            return AIExtractionResult.model_validate(holdout["expected"])

    def create_extractor(prompt: str) -> MockExtractor:
        prompts.append(prompt)
        return MockExtractor(prompt)

    candidate = tune_prompt(create_extractor, [practice], [holdout], attempts=3, repeats=2)

    assert len(prompts) == 2
    assert candidate == (prompts[-1] if holdout_passes else None)
    assert practice["message"] in prompts[-1]
    assert holdout["message"] not in prompts[-1]


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            errors.ClientError(400, {"error": {"details": [{"reason": "API_KEY_INVALID"}]}}),
            "HTTP 400: check GEMINI_API_KEY",
        ),
        (errors.ClientError(404, {"error": {"message": "private detail"}}), "check GEMINI_MODEL"),
        (
            errors.ClientError(429, {"error": {"message": "private detail"}}),
            "quota and rate limits",
        ),
        (httpx.ConnectError("private detail"), "Could not connect to Gemini"),
    ],
)
def test_extractor_reports_safe_provider_diagnostics(monkeypatch, failure, expected: str) -> None:
    def generate_content(**kwargs):
        raise failure

    client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
    monkeypatch.setattr(extractor.genai, "Client", lambda **kwargs: nullcontext(client))

    with pytest.raises(ExtractionProviderError, match=expected) as error:
        GeminiExtractor("test-key", "gemini-3.8-flash").extract("Please bring two pillows.")

    assert "private detail" not in str(error.value)
    assert "test-key" not in str(error.value)


def test_tuning_stops_at_first_provider_failure() -> None:
    cases = json.loads(DATASET_PATH.read_text())
    calls = []

    class OfflineExtractor:
        def extract(self, message: str) -> AIExtractionResult:
            calls.append(message)
            raise ExtractionProviderError("Gemini API HTTP 429: check quota")

    with pytest.raises(ExtractionProviderError, match="HTTP 429"):
        tune_prompt(
            lambda _prompt: OfflineExtractor(), cases[:2], cases[-1:], attempts=3, repeats=2
        )

    assert calls == [cases[0]["message"]]
