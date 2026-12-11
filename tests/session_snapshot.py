"""Read-only check for the API's ``GameSession`` (#720).

The never-read twins of #714 and #717 compare step replies, so a read that
changes a counter only the harvest receipt shows (``ledger.season_costs``)
survives them. This helper compares the session itself before and after the
reads.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from agrogame.api.state import GameSession


def _snapshot(s: GameSession) -> dict[str, Any]:
    # Lists are copied so that an append inside a read shows as a difference.
    return {
        "ledger": s.ledger.to_dict(),
        "run_count": s.run_count,
        "day_index": s.day_index,
        "current_date": s.current_date,
        "season_active": s.season_active,
        "season_settled": s.season_settled,
        "weather": list(s.weather),
        "pause_events": list(s.pause_events),
    }


def assert_reads_leave_session(
    s: GameSession, read: Callable[[], Any], n: int = 3
) -> None:
    """Call ``read`` ``n`` times; the session's snapshot must not change.

    ``read`` asserts its own HTTP status, so a failing read cannot pass here
    by changing nothing.
    """
    before = _snapshot(s)
    for _ in range(n):
        read()
    assert _snapshot(s) == before
