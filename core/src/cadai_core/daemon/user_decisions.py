"""Which endpoints record a USER's decision, and the one rule that guards them all.

A decision is the user's own: approving the summary, accepting a failed check, confirming the
print setup, measured calibration, the run options, the settings and the folders the AI may
read. Each of them is listed here, once, with how a test can trigger it; every handler asks
``require_user`` and nothing else decides who may call it. ``tests/daemon/test_user_decisions``
walks this table (and every other mutating route of the app) so a new endpoint cannot be
forgotten.

What the rule is and is NOT. A request that identifies itself as the MCP client
(``X-Cadai-Client: mcp``) is refused: the AI cannot decide by accident or over-eagerly. With
``--decision-key required`` the caller must also present the decision key
(``X-Cadai-Decision-Key``) that only the process that STARTED the daemon was handed (stdout
handshake; never the gate file, never the MCP layer). Neither is a security boundary against
a hostile local process of the same user: that process can read the gate file's token and
simply not send the header (``optional``), or read the app's memory (``required``). They stop
an AI client from deciding for the user, which is the failure they are for.
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from typing import Any, Literal

from starlette.requests import Request

from cadai_core.daemon.activity import CLIENT_HEADER
from cadai_core.daemon.errors import ApiError

DECISION_KEY_HEADER = "x-cadai-decision-key"
KEY_MODES = ("optional", "required")
DEFAULT_KEY_MODE = "optional"

Rule = Literal["always", "app_only_mode"]


@dataclass(frozen=True)
class UserOnly:
    """One user-decision endpoint. ``rule``: "always" refuses the MCP client; "app_only_mode"
    only while ``human_decisions == "app_only"`` (``relay`` hands the user's words through)."""

    key: str
    method: str
    route: str
    rule: Rule
    what: str
    #: A request body that triggers the rule (some endpoints only decide for a particular body).
    sample_body: dict[str, Any] | None = None


USER_ONLY: tuple[UserOnly, ...] = (
    UserOnly(
        "answers",
        "POST",
        "/v1/runs/{rid}/answers",
        "app_only_mode",
        "an answer to a decision question",
        {"answers": {"brief.approve.0123456789ab": "Onayla"}},
    ),
    UserOnly(
        "waive",
        "POST",
        "/v1/runs/{rid}/waive",
        "app_only_mode",
        "accepting a failed check",
        {"station": "numeric_verify", "check_ids": ["volume"], "reason": "the user accepts it"},
    ),
    UserOnly(
        "settings", "PUT", "/v1/settings", "always", "the settings", {"human_decisions": "relay"}
    ),
    UserOnly(
        "allowed_folders",
        "PUT",
        "/v1/settings/allowed-folders",
        "always",
        "the folders the AI may read inputs from",
        {"folders": []},
    ),
    UserOnly(
        "print_setup",
        "PUT",
        "/v1/print/setup",
        "always",
        "confirming a print setup (an unconfirmed proposal is the AI's to make)",
        {
            "machine": {"vendor": "V", "name": "M"},
            "filament": {"vendor": "V", "name": "F"},
            "process": {"vendor": "V", "name": "P"},
            "confirmed": True,
        },
    ),
    UserOnly(
        "calibration",
        "PUT",
        "/v1/print/calibration",
        "always",
        "calibration values (they come from the user's own calibration prints)",
        {
            "machine": {"vendor": "V", "name": "M"},
            "filament": {"vendor": "V", "name": "F"},
            "measured": False,
        },
    ),
    UserOnly(
        "options", "PUT", "/v1/runs/{rid}/options", "always", "the run options", {"print": False}
    ),
    UserOnly(
        "shutdown",
        "POST",
        "/v1/shutdown",
        "always",
        "stopping the daemon (the app does it when it takes the daemon over)",
    ),
    UserOnly(
        "slicer_update",
        "POST",
        "/v1/print/slicer/update",
        "always",
        "installing the slicer (hundreds of MB)",
    ),
)
BY_KEY = {e.key: e for e in USER_ONLY}

#: Every other mutating route and why it is not a user decision. The coverage test requires
#: each mutating route to be in USER_ONLY or here.
NOT_DECISIONS: dict[tuple[str, str], str] = {
    ("POST", "/v1/projects"): "a name, no decision",
    ("POST", "/v1/projects/{pid}/runs"): "starts a run",
    ("POST", "/v1/runs/{rid}/inputs"): "inputs: guarded by the input policy by path",
    ("POST", "/v1/runs/{rid}/advance"): "drives the line",
    ("POST", "/v1/runs/{rid}/retry"): "drives the line",
    ("POST", "/v1/runs/{rid}/rerun"): "drives the line",
    ("POST", "/v1/runs/{rid}/submissions"): "the AI's own work",
    ("POST", "/v1/runs/{rid}/cancel"): "stops the AI's run",
}


def new_decision_key() -> str:
    return secrets.token_urlsafe(32)


def is_mcp(request: Request) -> bool:
    return request.headers.get(CLIENT_HEADER, "").strip().lower() == "mcp"


def key_state(request: Request, expected: str | None) -> Literal["absent", "valid", "wrong"]:
    sent = request.headers.get(DECISION_KEY_HEADER)
    if not sent:
        return "absent"
    if expected is not None and hmac.compare_digest(sent.encode(), expected.encode()):
        return "valid"
    return "wrong"


def is_user_session(request: Request, mode: str, expected: str | None) -> bool:
    """Is this request the user's own app? With the key required: it carries the key; without:
    it does not call itself the MCP client. Used where the user's trust widens (their own
    drag-and-drop files)."""
    state = key_state(request, expected)
    if state == "wrong" or is_mcp(request):
        return False
    return state == "valid" if mode == "required" else True


def require_user(
    request: Request,
    key: str,
    *,
    human_decisions: str,
    decision_key: str | None,
    key_mode: str,
    triggered: bool = True,
    detail: str = "",
) -> None:
    """Refuse (403) unless the caller may decide ``key``. ``triggered``: False when the body
    shows this call is not the decision (a print-setup proposal)."""
    ep = BY_KEY[key]
    if not triggered or (ep.rule == "app_only_mode" and human_decisions != "app_only"):
        return
    state = key_state(request, decision_key)
    if is_mcp(request):
        raise ApiError(
            403,
            "forbidden",
            f"this decision is the user's ({ep.what}): they take it in the app{detail}",
            "show it to the user, tell them in one sentence that it is pending in the app, then "
            "STOP: the app tells you when it is your turn again. (A terminal-only setup can "
            "start the daemon with --human-decisions relay.)",
        )
    if state == "wrong":
        raise ApiError(403, "forbidden", "the decision key is wrong", "send the key of this daemon")
    if key_mode == "required" and state != "valid":
        raise ApiError(
            403,
            "decision_key_required",
            "decision not possible: this daemon was not started by the app, so the app has no "
            "decision key (karar verilemez: uygulamayı önce başlatın ya da daemon'u yeniden "
            "başlatın)",
            "start the app first, or restart the daemon from the app: it passes the key in the "
            f"{DECISION_KEY_HEADER} header",
        )
