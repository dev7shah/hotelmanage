import pytest

from app.ai.extractor import (
    AIExtractionResult,
    ExtractedNote,
    ExtractedTask,
    validate_and_normalize_extraction,
)


@pytest.mark.parametrize(
    ("message", "excerpt", "description", "quantity", "needs_review"),
    [
        ("Can I have extra towels?", "extra towels", "Deliver four bathrobes", 4, True),
        ("Can I have extra towels?", "extra towels", "Deliver bathrobes", None, True),
        ("Can I have extra towels?", "extra towels", "Deliver extra towels", 4, True),
        ("Can I have extra towels?", " ", "Deliver extra towels", None, True),
        ("Bring 12 towels", "2 towels", "Deliver towels", 2, True),
        ("Bring 2 pillows and towels", "2 pillows and towels", "Deliver towels", 2, True),
        ("Bring 2 or 3 towels", "2 or 3 towels", "Deliver or 3 towels", 2, True),
        ("Bring 2 or 3 towels", "3 towels", "Deliver towels", 3, True),
        ("Bring 2–3 towels", "3 towels", "Deliver towels", 3, True),
        ("Bring 2 towels", "towels", "Deliver towels", None, True),
        ("Bring 2 packs of towels", "2 packs of towels", "Deliver towels", 2, True),
        ("Bring 2 packs of towels", "towels", "Deliver towels", None, True),
        ("Bring 2 packs of towels", "2 packs of towels", "Deliver packs of towels", 2, False),
        ("Bring 2 towels", "2 towels", "Deliver 4 towels", 2, True),
        ("Can I have extra towels?", "extra towels", "Deliver extra towels", None, False),
        ("Please bring 2 pillows", "2 pillows", "Deliver 2 pillows", 2, False),
        ("Could we get two extra towels?", "two extra towels", "Deliver extra towels", 2, False),
    ],
)
def test_amenity_item_and_quantity_are_supported(
    message: str, excerpt: str, description: str, quantity: int | None, needs_review: bool
) -> None:
    result = AIExtractionResult(
        tasks=[
            ExtractedTask(
                type="amenity_delivery",
                description=description,
                quantity=quantity,
                source_excerpt=excerpt,
            )
        ]
    )

    validated = validate_and_normalize_extraction(message, result)

    assert validated.needs_review is needs_review


def test_mixed_request_preserves_the_ungiven_quantity_and_applies_a_today_note() -> None:
    result = AIExtractionResult(
        tasks=[
            ExtractedTask(
                type="amenity_delivery",
                description="Deliver extra towels",
                source_excerpt="extra towels",
            )
        ],
        notes=[
            ExtractedNote(
                type="skip_cleaning",
                content="Skip routine cleaning today",
                duration="today",
                source_excerpt="skip cleaning today",
            )
        ],
    )

    validated = validate_and_normalize_extraction(
        "Can I have extra towels, and please skip cleaning today?", result
    )

    assert not validated.needs_review
    assert validated.tasks[0].quantity is None
    assert validated.notes[0].duration == "today"


@pytest.mark.parametrize(
    ("message", "task_type", "excerpt", "description", "quantity", "needs_review"),
    [
        (
            "Tidy up the bathroom after 4 pm.",
            "stayover_cleaning",
            "Tidy up the bathroom",
            "Tidy up the bathroom",
            None,
            True,
        ),
        (
            "Tidy up the bathroom after 4 pm.",
            "stayover_cleaning",
            "Tidy up the bathroom after 4 pm",
            "Tidy up the bathroom after 4 pm",
            None,
            False,
        ),
        (
            "Tidy up the bathroom after 4 pm.",
            "stayover_cleaning",
            "Tidy up the bathroom after 4 pm",
            "Tidy up the bathroom after 5 pm",
            None,
            True,
        ),
        (
            "Deliver 2 spare washcloths by the door.",
            "amenity_delivery",
            "2 spare washcloths",
            "Deliver spare washcloths",
            2,
            True,
        ),
        (
            "Deliver 2 towels after 4 pm.",
            "amenity_delivery",
            "2 towels after 4 pm",
            "Deliver towels after 4 pm",
            2,
            False,
        ),
    ],
)
def test_tasks_preserve_timing_and_delivery_location(
    message, task_type, excerpt, description, quantity, needs_review
) -> None:
    result = AIExtractionResult(
        tasks=[
            ExtractedTask(
                type=task_type, source_excerpt=excerpt, description=description, quantity=quantity
            )
        ]
    )
    assert validate_and_normalize_extraction(message, result).needs_review is needs_review


def test_preference_content_can_leave_timing_in_the_duration_field() -> None:
    message = "We prefer no fragrance for the entire stay."
    result = AIExtractionResult(
        notes=[
            ExtractedNote(
                type="preference",
                source_excerpt="no fragrance for the entire stay",
                content="No fragrance",
                duration="stay",
            )
        ]
    )
    assert not validate_and_normalize_extraction(message, result).needs_review


@pytest.mark.parametrize(
    ("content", "duration"),
    [("Skip cleaning for the whole stay", "today"), ("Skip cleaning today", "stay")],
)
def test_review_note_with_invented_content_or_duration(content, duration) -> None:
    result = AIExtractionResult(
        notes=[
            ExtractedNote(
                type="skip_cleaning",
                content=content,
                duration=duration,
                source_excerpt="skip cleaning today",
            )
        ],
    )

    validated = validate_and_normalize_extraction("Please skip cleaning today.", result)

    assert validated.needs_review


@pytest.mark.parametrize(
    ("excerpt", "content", "needs_review"),
    [
        ("clean the bathroom today", "Do not clean the bathroom today", True),
        ("skip cleaning today", "Skip cleaning and leave the room unlocked today", True),
        ("do not clean the bathroom today", "Skip cleaning today", True),
        ("do not clean the bathroom today", "Do not clean the bathroom today", False),
    ],
)
def test_skip_note_preserves_polarity_and_scope(
    excerpt: str, content: str, needs_review: bool
) -> None:
    result = AIExtractionResult(
        notes=[
            ExtractedNote(
                type="skip_cleaning",
                content=content,
                duration="today",
                source_excerpt=excerpt,
            )
        ],
    )
    validated = validate_and_normalize_extraction(f"Please {excerpt}.", result)
    assert validated.needs_review is needs_review


def test_skip_note_cannot_omit_timing_from_its_quote() -> None:
    result = AIExtractionResult(
        notes=[
            ExtractedNote(
                type="skip_cleaning",
                content="Skip cleaning",
                source_excerpt="skip cleaning",
            )
        ]
    )
    validated = validate_and_normalize_extraction("Please skip cleaning today.", result)
    assert validated.needs_review


def test_natural_paraphrasing_of_tasks_and_notes_is_accepted() -> None:
    paraphrased = AIExtractionResult(
        tasks=[
            ExtractedTask(
                type="amenity_delivery",
                description="Deliver bath towels",
                quantity=3,
                source_excerpt="3 extra bath towels delivered to the room",
            ),
            ExtractedTask(
                type="stayover_cleaning",
                description="Tidy room and empty bins",
                quantity=None,
                source_excerpt="tidy up our room and empty the bins",
            ),
        ],
        notes=[
            ExtractedNote(
                type="skip_cleaning",
                content="Skip routine cleaning for rest of stay",
                duration="stay",
                source_excerpt="don't service our room for the rest of our stay",
            ),
            ExtractedNote(
                type="preference",
                content="Prefers hypoallergenic pillows",
                duration=None,
                source_excerpt="prefer hypoallergenic pillows",
            ),
        ],
    )
    validated = validate_and_normalize_extraction(
        (
            "Could we get 3 extra bath towels delivered to the room? Please don't service our "
            "room for the rest of our stay, and we prefer hypoallergenic pillows."
        ),
        AIExtractionResult(
            tasks=[paraphrased.tasks[0]],
            notes=paraphrased.notes,
        ),
    )
    assert not validated.needs_review
    assert validated.tasks[0].quantity == 3

    stayover_only = validate_and_normalize_extraction(
        "Could you tidy up our room and empty the bins?",
        AIExtractionResult(tasks=[paraphrased.tasks[1]]),
    )
    assert not stayover_only.needs_review


def test_negation_and_contradictory_instructions_escalate_to_review() -> None:
    negated_task = validate_and_normalize_extraction(
        "Please do not deliver extra towels today.",
        AIExtractionResult(
            tasks=[
                ExtractedTask(
                    type="amenity_delivery",
                    description="Deliver extra towels",
                    quantity=None,
                    source_excerpt="extra towels",
                )
            ]
        ),
    )
    assert negated_task.needs_review

    negated_skip = validate_and_normalize_extraction(
        "Please don't skip cleaning today, we want service.",
        AIExtractionResult(
            notes=[
                ExtractedNote(
                    type="skip_cleaning",
                    content="Skip cleaning today",
                    duration="today",
                    source_excerpt="skip cleaning today",
                )
            ]
        ),
    )
    assert negated_skip.needs_review

    contradictory = validate_and_normalize_extraction(
        "Please skip cleaning today, and also come refresh our room now.",
        AIExtractionResult(
            tasks=[
                ExtractedTask(
                    type="stayover_cleaning",
                    description="Refresh room",
                    quantity=None,
                    source_excerpt="refresh our room",
                )
            ],
            notes=[
                ExtractedNote(
                    type="skip_cleaning",
                    content="Skip cleaning today",
                    duration="today",
                    source_excerpt="skip cleaning today",
                )
            ],
        ),
    )
    assert contradictory.needs_review


def test_mixed_supported_and_unsupported_requests_escalate_without_silent_drop() -> None:
    mixed_with_unhandled = validate_and_normalize_extraction(
        "Please bring 2 towels and extend our checkout to 4pm.",
        AIExtractionResult(
            tasks=[
                ExtractedTask(
                    type="amenity_delivery",
                    description="Deliver towels",
                    quantity=2,
                    source_excerpt="2 towels",
                )
            ],
            unhandled_clauses=["extend our checkout to 4pm"],
            needs_review=False,
        ),
    )
    assert mixed_with_unhandled.needs_review
    assert "4pm" in (mixed_with_unhandled.review_reason or "")

    # Even if model failed to populate unhandled_clauses on an unsupported AC ask, escalate safely
    mixed_model_dropped = validate_and_normalize_extraction(
        "Could you bring 2 extra pillows and fix the AC?",
        AIExtractionResult(
            tasks=[
                ExtractedTask(
                    type="amenity_delivery",
                    description="Deliver extra pillows",
                    quantity=2,
                    source_excerpt="2 extra pillows",
                )
            ],
            needs_review=False,
        ),
    )
    assert mixed_model_dropped.needs_review

    # Model-provided explanation is preserved when already flagged needs_review=True
    mixed_flagged = validate_and_normalize_extraction(
        "Could we get more hangers later today and someone to check the AC?",
        AIExtractionResult(
            tasks=[
                ExtractedTask(
                    type="amenity_delivery",
                    description="Deliver extra hangers",
                    quantity=None,
                    source_excerpt="more hangers",
                )
            ],
            unhandled_clauses=["someone to check the AC"],
            needs_review=True,
            review_reason="Contains unsupported AC maintenance request",
        ),
    )
    assert mixed_flagged.needs_review
    assert mixed_flagged.review_reason == "Contains unsupported AC maintenance request"
