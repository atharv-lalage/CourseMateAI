"""Helpers for invoking parser-backed structured output chains."""

import re
from typing import Any

from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import Runnable


class InvalidStudyOutput(ValueError):
    """A generated study item failed a local quality check."""


def passage_pages(passages: list[str]) -> set[int]:
    """Only the leading repository marker is trusted, never markers in PDF text."""
    return {
        int(match[1]) for passage in passages
        if (match := re.match(r"\[Document page ([1-9]\d*)\]\n", passage))
    }


def invoke_output_chain(
    client: Any,
    chain: Runnable,
    values: dict[str, Any],
    output_name: str,
) -> Any:
    try:
        return client.invoke_chain(chain, values, name=output_name)
    except OutputParserException as error:
        raise InvalidStudyOutput(f"Generated {output_name} failed validation") from error
