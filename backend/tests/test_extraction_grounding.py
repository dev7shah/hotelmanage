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
        ("Bring 2 towels", "2 towels", "Deliver 4 towels", 2, True),
        ("Can I have extra towels?", "extra towels", "Deliver extra towels", None, False),
        ("Please bring 2 pillows", "2 pillows", "Deliver 2 pillows", 2, False),
        ("Could we get two extra towels?", "two extra towels", "Deliver extra towels", 2, False),
        ("¿Pueden traer 2 almohadas extra?", "2 almohadas extra", "almohadas extra", 2, False),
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
