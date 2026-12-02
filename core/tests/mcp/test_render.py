"""Summary text: what the model reads after every line call."""

from __future__ import annotations

from cadai_core.mcp.render import render_summary

from . import samples as s


def test_running_says_to_wait_instead_of_polling() -> None:
    text = render_summary(s.running())
    assert "Status: running at numeric_verify." in text
    assert "passed: intake, analysis, route, build" in text
    assert "pending: visual_verify" in text
    assert "line wait" in text and "do not poll" in text


def test_idle_says_to_add_input_then_advance() -> None:
    text = render_summary(s.idle())
    assert "Status: idle" in text and "line add_input" in text and "line advance" in text


def test_halted_names_station_check_numbers_fix_and_rerun() -> None:
    text = render_summary(s.halted())
    assert "HALTED at numeric_verify (attempt 2)" in text
    assert "failed: numeric_verify (1 failed gate)" in text and " x2" not in text
    assert "hole.2.position [failed]: expected x=10.0 mm, measured x=12.4 mm" in text
    assert "fix: move hole 2 by -2.4 mm along X in the build script (fix at station: build)" in text
    assert "line rerun station=build" in text


def test_halted_without_fix_station_suggests_retry_of_the_same_station() -> None:
    b = s.blocking(checks=[s.check(fix_station=None)])
    text = render_summary(
        s.summary("halted", s.stations(numeric_verify="failed:1"), "numeric_verify", b)
    )
    assert "line retry (re-runs numeric_verify)" in text and "line rerun" not in text


def test_halted_with_two_fix_stations_picks_the_earliest() -> None:
    b = s.blocking(
        checks=[s.check(id="a", fix_station="mesh_prep"), s.check(id="b", fix_station="analysis")]
    )
    text = render_summary(
        s.summary("halted", s.stations(printability="failed:1"), "printability", b)
    )
    assert "line rerun station=analysis" in text


def test_waivable_check_is_for_the_user_only() -> None:
    b = s.blocking(checks=[s.check(waivable=True, fix_station=None)])
    text = render_summary(
        s.summary("halted", s.stations(visual_verify="failed:1"), "visual_verify", b)
    )
    assert "only the user can accept this, in the app" in text
    assert "tell the user" in text
    assert "line rerun" not in text


def test_mixed_waivable_and_fixable_keeps_the_fix_and_warns() -> None:
    b = s.blocking(checks=[s.check(id="a"), s.check(id="b", waivable=True)])
    text = render_summary(
        s.summary("halted", s.stations(printability="failed:1"), "printability", b)
    )
    assert "line rerun station=build" in text
    assert "Waivable checks: only the user can accept them" in text


def test_crashed_station_reports_the_error_and_suggests_retry() -> None:
    b = s.blocking(checks=[], error="RuntimeError: boom", text="RuntimeError: boom")
    text = render_summary(s.summary("halted", s.stations(build="failed:1"), "build", b))
    assert "Error: RuntimeError: boom" in text and "line retry (re-runs build)" in text


def test_many_checks_are_capped_and_point_to_detail_full() -> None:
    checks = [s.check(id=f"c{i}") for i in range(8)]
    text = render_summary(
        s.summary(
            "halted",
            s.stations(numeric_verify="failed:1"),
            "numeric_verify",
            s.blocking(checks=checks),
        )
    )
    assert "c2 [failed]" in text and "c3 [failed]" not in text
    assert "+5 more blocking checks: use detail=full" in text


def test_waiting_user_lists_questions_and_tells_to_ask_the_user() -> None:
    text = render_summary(s.waiting())
    assert "waiting for the user at analysis" in text
    assert "[wall_mm]\n> What wall thickness do you want?\nunit: mm" in text
    assert "ask the user" in text and "do not guess" in text
    assert 'answers={"wall_mm":"<reply to wall_mm>"}' in text


def test_question_options_are_shown() -> None:
    q = [{"id": "mat", "text": "Material?", "options": ["PLA", "PETG"], "unit": None}]
    b = s.blocking("analysis", [], q, text="1 question(s)")
    text = render_summary(
        s.summary("waiting_user", s.stations(analysis="waiting_user:1"), "analysis", b)
    )
    assert "\noptions: PLA | PETG" in text and "(unit" not in text


def test_completed_is_final_and_asks_to_report() -> None:
    text = render_summary(s.completed())
    assert "Status: completed. Every station passed." in text and "report the result" in text


def test_completed_with_waived_checks_warns() -> None:
    text = render_summary(s.completed(waived=True))
    assert "completed with warnings" in text
    assert "visual_verify (1 failed gate) [1 waived]" in text
    assert "the user accepted failed checks at visual_verify" in text


def test_cancelled_points_to_a_new_run() -> None:
    text = render_summary(s.cancelled())
    assert "cancelled (final)" in text and "project new_run" in text


def test_long_values_are_clipped() -> None:
    b = s.blocking(checks=[s.check(message="x" * 5000, actual={"k": "y" * 5000})])
    text = render_summary(
        s.summary("halted", s.stations(numeric_verify="failed:1"), "numeric_verify", b)
    )
    assert len(text) < 1500


def test_waiting_agent_gives_the_instructions_verbatim_and_a_ready_submit_call() -> None:
    payload = s.waiting_agent()
    text = render_summary(payload)
    assert "Status: waiting for YOUR work at analysis (attempt 2)." in text
    instructions = payload["blocking"]["work"][0]["instructions"]
    assert f"- brief (design_brief): {instructions}" in text  # not clipped, not reworded
    assert (
        '{"action":"submit","run_id":"' + s.RID + '","station":"analysis",'
        '"work_id":"brief","content":"<your work>"}'
    ) in text
    assert "do not ask the user" in text
    assert "submit never moves the line: after the last one call line advance" in text
    assert "waiting agent: analysis" in text


def test_waiting_agent_shows_the_longest_allowed_instruction_in_full() -> None:
    longest = "x" * 1200
    work = [{"id": "brief", "kind": "other", "instructions": longest}]
    assert longest in render_summary(s.waiting_agent(work))


def test_many_work_items_are_capped_and_point_to_detail_full() -> None:
    work = [{"id": f"w{i}", "kind": "other", "instructions": "do it"} for i in range(6)]
    text = render_summary(s.waiting_agent(work))
    assert "- w3 (other)" in text and "- w4 (other)" not in text
    assert "+2 more items: use detail=full" in text


def test_cancelling_tells_to_wait_and_that_the_result_is_discarded() -> None:
    text = render_summary(s.cancelling())
    assert "CANCELLING" in text and "discarded" in text and "line wait" in text


def test_waiting_turns_are_not_counted_as_attempts() -> None:
    sts = s.stations(
        intake="passed:1", analysis="passed:5", build="passed:3:1", numeric_verify="failed:2:2"
    )
    text = render_summary(s.summary("halted", sts, "numeric_verify", s.blocking()))
    assert "passed: intake, analysis, build (1 failed gate)" in text
    assert "failed: numeric_verify (2 failed gates)" in text
    assert " x5" not in text and " x3" not in text


def _ask(*questions: dict) -> str:
    b = s.blocking("analysis", [], list(questions), text=f"{len(questions)} question(s)")
    return render_summary(
        s.summary("waiting_user", s.stations(analysis="waiting_user:1"), "analysis", b)
    )


def test_a_multi_line_question_is_given_in_full_with_its_line_breaks() -> None:
    summary = (
        "Plaka 40x20x5\n\nAna ölçüler\n- X 60 mm, Y 40 mm, Z 34 mm\n\nDelikler\n"
        "- h1: Ø4,5 mm, konum (8,00; 25,00; 5,00)\n\nAmaç\nDuvara asılan braket\n"
        'Bu özet doğru mu? Doğruysa "Onayla" seçeneğini seçin.'
    )
    text = _ask({"id": "brief.approve.abc", "text": summary, "options": ["Onayla"], "unit": None})
    quoted = "\n".join("> " + line if line else ">" for line in summary.split("\n"))
    assert quoted in text
    assert "Z 34 mm" in text and "truncated" not in text
    assert "\noptions: Onayla" in text


def test_a_very_long_question_is_cut_with_an_explicit_note() -> None:
    from cadai_core.mcp.render import MAX_QUESTION_CHARS

    text = _ask({"id": "q1", "text": "x" * (MAX_QUESTION_CHARS + 500), "options": [], "unit": None})
    assert "x" * MAX_QUESTION_CHARS in text and "x" * (MAX_QUESTION_CHARS + 1) not in text
    assert "[truncated: the full text is in the app]" in text
    exact = _ask({"id": "q1", "text": "y" * MAX_QUESTION_CHARS, "options": [], "unit": None})
    assert "truncated" not in exact


def test_the_next_line_shows_the_answer_call_with_every_question_id() -> None:
    qs = [
        {"id": f"brief.confirm.p{i}", "text": f"Q{i}?", "options": [], "unit": "mm"}
        for i in range(3)
    ]
    text = _ask(*qs)
    for i in range(3):
        assert f'"brief.confirm.p{i}":"<reply to brief.confirm.p{i}>"' in text
    assert "each one in full" in text and "in the app" in text
