"""The marker for a test that is written before its code.

    from skeleton import skeleton

    class Hold(unittest.TestCase):
        @skeleton("4f1c22", by="9b1e04c2")
        def test_hold_survives_restart(self) -> None:
            ...

unittest skips the test and says why: "waits for 4f1c22, tests by 9b1e04c2".
Whoever writes the code takes the line away, sees the test fail for the
reason it names, and makes it pass.

Copy this file beside your tests. Standard library only; Python 3.9 or later.
"""
from __future__ import annotations

import unittest
from collections.abc import Callable
from typing import Any, TypeVar

# a test method, or a whole TestCase class: returned as the same type
Test = TypeVar("Test", bound="Callable[..., Any]")


def skeleton(of: str, by: str, replaces: str = "") -> Callable[[Test], Test]:
    """Skip the test until the thing it waits for is built.

    `of` is the key of that design or task, `by` the hand that wrote the test
    (a short key, never a name), `replaces` the old test that is removed when
    this one is switched on. An empty `of` or `by` is a ValueError: nobody
    could tell what the test waits for, or who may switch it on.
    """
    if not of.strip() or not by.strip():
        raise ValueError(f"skeleton(of={of!r}, by={by!r}): both need a key")
    why = f"waits for {of}, tests by {by}"
    return unittest.skip(f"{why}, replaces {replaces}" if replaces else why)
