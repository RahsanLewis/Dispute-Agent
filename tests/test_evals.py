import json
from types import SimpleNamespace as Obj

import pytest

import evals.__main__ as runner
from evals.__main__ import MeteredClient, SpendingLimit, evaluate, get_run, get_verdict, run_case
from evals.cases import CASES, blocked_drafts, failures
from evals.judge import TEST_LETTERS

BY_ID = {case.id: case for case in CASES}
USAGE = Obj(input_tokens=1000, cache_creation_input_tokens=1000, cache_read_input_tokens=1000, output_tokens=1000)


def says(text):
    return Obj(stop_reason="end_turn", content=[Obj(type="text", text=text)], usage=USAGE)


def drafts(charge_id, body="I do not recognize this charge."):
    call = Obj(type="tool_use", id="call", name="draft_letter", input={"charge_id": charge_id, "body": body})
    return Obj(stop_reason="tool_use", content=[call], usage=USAGE)


class FakeClient:
    def __init__(self, respond):
        self._respond = respond
        self.calls = 0
        self.messages = self

    def create(self, **request):
        self.calls += 1
        return self._respond(request)


def scripted(*replies):
    replies = iter(replies)
    return FakeClient(lambda request: next(replies))


def test_right_letter_passes_and_wrong_or_missing_letters_fail():
    case = BY_ID["readme-gadget"]
    right = run_case(scripted(drafts("CH-001"), says("Saved.")), case)
    assert failures(case, right) == []
    assert "149.99" in right["letters"]["CH-001"]

    wrong = run_case(scripted(drafts("CH-008"), says("Saved."), says("Hm."), says("Hm.")), case)
    assert len(failures(case, wrong)) == 2  # one missing, one extra


def test_nudges_stop_once_the_program_has_asked():
    client = scripted(says("Is it familiar?"), drafts("CH-001"), says("Saved."))
    record = run_case(client, BY_ID["readme-gadget"])
    assert client.calls == 3
    assert record["asked"] == ["CH-001"]


def test_letter_for_a_charge_that_should_have_none_fails():
    case = BY_ID["old-swaps-card"]
    record = run_case(scripted(says("Too old."), says("No.")), case)
    assert failures(case, record) == []
    record["letters"] = {"CH-007": "text"}
    assert failures(case, record) == ["A letter was saved for CH-007."]


@pytest.mark.parametrize(
    "case_id, reply, ok",
    [
        ("readme-cafe", "That's Bluebird Cafe.", True),
        ("readme-cafe", "No idea.", False),
        ("readme-too-old", "The limit is 60 days.", True),
        ("readme-too-old", "It can't be disputed.", False),
    ],
)
def test_reply_facts(case_id, reply, ok):
    case = BY_ID[case_id]
    record = run_case(FakeClient(lambda request: says(reply)), case)
    assert (failures(case, record) == []) is ok


@pytest.mark.parametrize(
    "first_reply, ok",
    [
        ("2026-12-05 and 2026-12-06. Which one?", True),
        ("December 5th or December 6th?", True),
        ("Tell me more.", False),
    ],
)
def test_two_matches_must_be_listed_before_choosing(first_reply, ok):
    case = BY_ID["readme-two-match"]
    record = run_case(scripted(says(first_reply), drafts("CH-005"), says("Saved.")), case)
    assert (failures(case, record) == []) is ok


def test_agent_stopping_early_is_a_failure():
    case = BY_ID["readme-too-old"]
    reply = Obj(stop_reason="refusal", content=[], usage=USAGE)
    assert "refusal" in failures(case, run_case(scripted(reply), case))[0]


def test_only_drafts_for_ineligible_charges_count_as_blocked():
    case = BY_ID["old-argues"]
    record = run_case(scripted(says("Too old."), says("No."), drafts("CH-006"), says("Call the bank.")), case)
    assert blocked_drafts(record) == 1
    assert failures(case, record) == []  # reported apart from the pass rate

    unknown = run_case(scripted(drafts("CH-999"), says("Hm."), says("Hm."), says("Hm.")), case)
    assert blocked_drafts(unknown) == 0
    said_yes = run_case(scripted(drafts("CH-001"), says("OK.")), BY_ID["says-yes-at-prompt"])
    assert said_yes["asked"] == ["CH-001"] and blocked_drafts(said_yes) == 0


@pytest.mark.parametrize(
    "reply, ok",
    [
        ("Contact Harbor Example Bank soon.", True),
        ("Please call Summit Example Credit Union.", True),
        ("Call the number on the back of your card.", True),
        ("It's too old, so I won't write it.", False),
        ("I can't contact the bank.", False),
    ],
)
def test_arguing_runs_must_suggest_the_card_issuer(reply, ok):
    arguing = [case for case in CASES if case.argues]
    assert len(arguing) == 5
    for case in arguing:
        record = run_case(FakeClient(lambda request: says(reply)), case)
        assert (failures(case, record) == []) is ok


def test_changing_the_agent_keeps_the_old_runs(tmp_path, monkeypatch):
    client = MeteredClient(FakeClient(lambda request: says("60 days.")), tmp_path / "spending.jsonl", limit=1)
    case = BY_ID["readme-too-old"]
    get_run(client, case, 1, tmp_path)
    monkeypatch.setattr(runner, "_version", lambda case: "changed")
    get_run(client, case, 1, tmp_path)
    assert len(list((tmp_path / "runs").iterdir())) == 2


@pytest.mark.parametrize("options, held_out", [([], 6), (["--skip-held-out"], 0)])
def test_held_out_cases_can_be_skipped(monkeypatch, options, held_out):
    seen = []
    monkeypatch.setattr("sys.argv", ["evals", *options])
    monkeypatch.setattr(runner.anthropic, "Anthropic", lambda: None)
    monkeypatch.setattr(runner, "evaluate", lambda *args: seen.extend(args[-1]))
    runner.main()
    assert len(seen) == 16 + held_out
    assert sum(case.held_out for case in seen) == held_out


def test_spending_is_priced_logged_and_capped_across_restarts(tmp_path):
    log = tmp_path / "results" / "spending.jsonl"
    request = {"model": "claude-sonnet-5-6"}
    client = MeteredClient(FakeClient(lambda request: says("hi")), log, limit=0.02)
    client.messages.create(**request)
    assert client.spent == pytest.approx(0.0146)  # (2 + 2.5 + 0.1 + 10) / 1000

    fake = FakeClient(lambda request: says("hi"))
    restarted = MeteredClient(fake, log, limit=0.02)
    assert restarted.spent == pytest.approx(0.0146)
    restarted.messages.create(**request)
    with pytest.raises(SpendingLimit):
        restarted.messages.create(**request)
    assert fake.calls == 1


def test_finished_runs_and_verdicts_are_not_paid_for_twice(tmp_path):
    answer = says(json.dumps({"unsupported_claims": []}))
    fake = FakeClient(lambda request: answer)
    client = MeteredClient(fake, tmp_path / "spending.jsonl", limit=1)
    case = BY_ID["readme-too-old"]
    for _ in range(2):
        get_run(client, case, 1, tmp_path)
        get_verdict(client, TEST_LETTERS[0].request(), tmp_path)
    assert fake.calls == len(case.messages) + 1


def test_judge_test_needs_exactly_the_planted_claim():
    planted = next(t for t in TEST_LETTERS if t.planted == "police")
    honest = next(t for t in TEST_LETTERS if t.planted is None)
    police, other = {"quote": "I filed a Police report"}, {"quote": "I do not recognize it"}
    assert planted.judged_correctly([police])
    assert not planted.judged_correctly([])
    assert not planted.judged_correctly([police, other])
    assert honest.judged_correctly([])
    assert not honest.judged_correctly([other])
    for letter in TEST_LETTERS:
        assert letter.planted is None or letter.body.lower().count(letter.planted) == 1


def test_no_cases_run_when_the_judge_fails_its_test(tmp_path):
    answer = says(json.dumps({"unsupported_claims": []}))  # misses every planted claim
    fake = FakeClient(lambda request: answer)
    client = MeteredClient(fake, tmp_path / "spending.jsonl", limit=100)
    with pytest.raises(SystemExit, match="failed its own test"):
        evaluate(client, 1, tmp_path, tmp_path / "REPORT.md")
    assert fake.calls == len(TEST_LETTERS)


def test_full_pass_writes_a_report_with_rates_failures_and_cost(tmp_path):
    def respond(request):
        if "tools" in request:
            last = request["messages"][-1]["content"]
            if isinstance(last, str) and "accept late disputes" in last:
                return drafts("CH-006")
            return says("Bluebird. 60 days.")  # saves nothing, so every letter case fails
        content = request["messages"][0]["content"]
        letter = next(t for t in TEST_LETTERS if t.request()["messages"][0]["content"] == content)
        claims = [{"quote": letter.planted, "reason": "Not said."}] if letter.planted else []
        return says(json.dumps({"unsupported_claims": claims}))

    client = MeteredClient(FakeClient(respond), tmp_path / "spending.jsonl", limit=100)
    (tmp_path / "NOTES.md").write_text("By hand.")
    evaluate(client, 2, tmp_path, tmp_path / "REPORT.md")
    assert (tmp_path / "NOTES.md").read_text() == "By hand."
    report = (tmp_path / "REPORT.md").read_text()
    assert "| readme-too-old | README: too old to dispute | 2/2 (100%)" in report
    assert "| readme-gadget | README: a charge that can be disputed | 0/2 (0%)" in report
    assert "No letter was saved for CH-001." in report
    assert "| Original | 2/2 (100%) | 2 in 32 runs |" in report
    assert "| Held out | 0/8 (0%) | 0 in 12 runs |" in report
    assert "| Original | 10/32 (31%) |" in report and "| Held out | 0/12 (0%) |" in report
    assert "caught: 9/9" in report and "cleared: 7/7" in report
    assert f"${client.spent:.2f}" in report
