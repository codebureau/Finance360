"""The pasted page's limits (ADR-0022 section 5): a pure check on the text, in memory.

Unit tests (issue #139): the limit was asserted through the service with a real database and a
40,000 character page run through the matcher; the check itself needs neither.
"""

from __future__ import annotations

import pytest

from finance360.capabilities.rulecapture import service
from finance360.core.errors import ValidationError

LIMIT = service.MAX_PAGE_CHARS


def test_the_limit_is_forty_thousand_characters() -> None:
    assert LIMIT == 40_000


def test_a_page_of_exactly_the_limit_is_read_and_one_over_is_refused() -> None:
    assert service.trimmed_page("x" * LIMIT) == "x" * LIMIT
    with pytest.raises(ValidationError) as caught:
        service.trimmed_page("x" * (LIMIT + 1))
    (error,) = caught.value.errors
    assert error.field == "page_text" and "40,000" in error.message
    assert "40,001 characters" in error.message


def test_the_limit_counts_the_trimmed_text() -> None:
    assert service.trimmed_page("  \n" + "x" * LIMIT + "\n  ") == "x" * LIMIT


@pytest.mark.parametrize("blank", ["", "   \n", "\t"])
def test_a_blank_page_is_refused(blank: str) -> None:
    with pytest.raises(ValidationError) as caught:
        service.trimmed_page(blank)
    assert caught.value.errors[0].field == "page_text"
