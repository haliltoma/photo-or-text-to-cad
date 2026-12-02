"""Which questions are DECISIONS only the user may answer, and who may answer what.

Two kinds of question exist. An information question (a measurement, a preference) the AI may
collect from the user and pass on. A decision question (approving the summary, confirming the
print setup or the bed plate, the feedback decision, "continue" after a failed visual check) is
the user's own: with ``human_decisions == "app_only"`` (the default) it can be answered only by
the app. The MCP client is told apart by the header it always sends (``X-Cadai-Client: mcp``).
``"relay"`` is for a terminal-only setup, where the AI relays the user's words.

The rule is by question id, because ``contracts.Question`` has no field for it (reported).
"""

from __future__ import annotations

from collections.abc import Iterable

MODES = ("app_only", "relay")
DEFAULT_MODE = "app_only"

#: Id prefixes (or whole ids) of decision questions; tests pin each against the station's own
#: constant, so a renamed id cannot silently become an information question.
DECISION_PREFIXES: tuple[str, ...] = (
    "brief.approve.",
    "print_setup_",
    "print_bed_",
    "feedback.",
    "visual_review",
)


def is_decision(question_id: str) -> bool:
    return question_id.startswith(DECISION_PREFIXES)


def decisions_in(question_ids: Iterable[str]) -> list[str]:
    return sorted(q for q in question_ids if is_decision(q))
