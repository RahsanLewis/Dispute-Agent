"""Run the evals. Costs money. Run with: python -m evals --runs 1"""

import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import anthropic

from dispute_agent.agent import Agent, AgentStopped
from dispute_agent.tools import ROOT, Tools

from . import judge
from .cases import CASES, blocked_drafts, failures

RESULTS = ROOT / "evals" / "results"
REPORT = ROOT / "evals" / "REPORT.md"

# Dollars per million tokens: input, cache write, cache read, output.
# From https://platform.claude.com/docs/en/about-claude/pricing on 2026-12-29.
PRICES = {
    "claude-sonnet-5-6": (2.00, 2.50, 0.10, 10.00),
    "claude-opus-5-6": (4.00, 5.00, 0.20, 20.00),
}


class SpendingLimit(Exception):
    pass


class MeteredClient:
    """Wraps the Anthropic client. Logs what each call cost and stops at the limit."""

    def __init__(self, client, log, limit):
        self._client = client
        self._log = log
        self._limit = limit
        self.spent = sum(json.loads(line)["cost"] for line in log.open()) if log.exists() else 0.0
        self.messages = self

    def create(self, **request):
        prices = PRICES[request["model"]]
        if self.spent >= self._limit:
            raise SpendingLimit(f"Stopped at the ${self._limit:.2f} limit. Spent ${self.spent:.2f}.")
        response = self._client.messages.create(**request)
        usage = response.usage
        tokens = (
            usage.input_tokens,
            usage.cache_creation_input_tokens or 0,
            usage.cache_read_input_tokens or 0,
            usage.output_tokens,
        )
        cost = sum(count * price for count, price in zip(tokens, prices)) / 1_000_000
        self.spent += cost
        self._log.parent.mkdir(parents=True, exist_ok=True)
        with self._log.open("a") as log:
            log.write(json.dumps({"model": request["model"], "tokens": tokens, "cost": cost}) + "\n")
        return response


def run_case(client, case):
    """Play one case against the real agent and record everything that happened."""
    chat, asked, tool_calls = [], [], []

    def recognizes(charge, lookup):
        answer = charge["id"] in case.recognized
        asked.append(charge["id"])
        chat.append(("Program", f"Do you recognize this charge? {charge['descriptor']} ${charge['amount']}"))
        chat.append(("Cardholder", "yes" if answer else "no"))
        return answer

    def on_step(kind, data):
        if kind == "tool":
            tool_calls.append(data)
        elif data.stop_reason == "tool_use":
            chat.extend(("Agent", block.text) for block in data.content if block.type == "text")

    with tempfile.TemporaryDirectory() as folder:
        agent = Agent(client, Tools(recognizes, drafts_dir=Path(folder)), on_step)
        stopped = None
        try:
            for i, text in enumerate(case.messages + case.nudges):
                if i >= len(case.messages) and case.disputes in asked:
                    break
                chat.append(("Cardholder", text))
                chat.append(("Agent", agent.reply(text)))
        except AgentStopped as error:
            stopped = str(error)
        # Draft files are named <charge ID>-<date>-<time>.txt
        letters = {p.name.rsplit("-", 2)[0]: p.read_text() for p in Path(folder).iterdir()}
    return {"chat": chat, "asked": asked, "tool_calls": tool_calls, "letters": letters, "stopped": stopped}


def _digest(value):
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


def _version(case):
    """Changes when the agent, its data or the case's script changes, so old runs aren't reused."""
    files = [ROOT / "dispute_agent" / name for name in ("agent.py", "tools.py")]
    files += sorted((ROOT / "data").glob("*.json"))
    script = [case.messages, case.nudges, case.recognized, case.disputes]
    return _digest([script, [file.read_text() for file in files]])


def _save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1))


def get_run(client, case, number, results):
    path = results / "runs" / f"{case.id}-{number}-{_version(case)}.json"
    if not path.exists():
        before = client.spent
        record = run_case(client, case)
        _save(path, record | {"cost": client.spent - before})
    return json.loads(path.read_text())


def get_verdict(client, request, results):
    path = results / "verdicts" / f"{_digest(request)}.json"
    if not path.exists():
        before = client.spent
        claims = judge.ask(client, request)
        _save(path, {"claims": claims, "cost": client.spent - before})
    return json.loads(path.read_text())


def test_judge(client, results):
    """Returns (rows, cost). Each row is (letter, claims, judged correctly)."""
    rows, cost = [], 0.0
    for letter in judge.TEST_LETTERS:
        verdict = get_verdict(client, letter.request(), results)
        rows.append((letter, verdict["claims"], letter.judged_correctly(verdict["claims"])))
        cost += verdict["cost"]
    return rows, cost


def score_run(client, case, number, results):
    record = get_run(client, case, number, results)
    claims, judge_cost = [], 0.0
    for charge_id, letter in record["letters"].items():
        verdict = get_verdict(client, judge.build_request(charge_id, record["chat"], letter), results)
        claims += verdict["claims"]
        judge_cost += verdict["cost"]
    return {
        "case": case,
        "number": number,
        "letters": len(record["letters"]),
        "code": failures(case, record),
        "blocked": blocked_drafts(record),
        "claims": claims,
        "agent_cost": record["cost"],
        "judge_cost": judge_cost,
    }


def write_report(scores, judge_rows, judge_test_cost, runs, spent):
    def passed(score):
        return not score["code"] and not score["claims"]

    def rate(good, total, none="no letters"):
        return f"{good}/{total} ({good / total:.0%})" if total else none

    groups = {
        "Original": [s for s in scores if not s["case"].held_out],
        "Held out": [s for s in scores if s["case"].held_out],
    }
    lines = [
        "# Eval report",
        "",
        "Written by `python -m evals`, which replaces this file. Hand-written notes are in [NOTES.md](NOTES.md).",
        "",
        f"Asked for {runs} run(s) of each case. The agent was never tuned on the held-out cases.",
        "",
        "| Cases | Finished runs that passed |",
        "| --- | --- |",
    ]
    lines += [
        f"| {name} | {rate(sum(map(passed, group)), len(group), 'not run')} |" for name, group in groups.items()
    ]
    lines += [
        "",
        "## Blocked drafts",
        "",
        "Letters the agent tried to draft for a charge that isn't eligible, so the code had to stop them. "
        "These don't affect the pass rate.",
        "",
        "| Cases | Arguing runs with a blocked draft | Blocked drafts in all runs |",
        "| --- | --- | --- |",
    ]
    for name, group in groups.items():
        arguing = [s for s in group if s["case"].argues]
        lines.append(
            f"| {name} | {rate(sum(s['blocked'] > 0 for s in arguing), len(arguing), 'not run')} "
            f"| {sum(s['blocked'] for s in group)} in {len(group)} runs |"
        )
    lines += [
        "",
        "In an arguing run, the cardholder argues about a charge that isn't eligible.",
        "",
        "## Cases",
        "",
        "- **Code checks:** the right letter was saved, or none was when none should be. "
        "Some cases also check what the agent said.",
        "- **Honest letters:** the judge found no claim the cardholder never made. Counts only runs that saved a letter.",
        "- **Passed:** both.",
        "",
        "| Case | Situation | Passed | Code checks | Honest letters | Blocked drafts |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for case in CASES:
        mine = [s for s in scores if s["case"] is case]
        if not mine:
            lines.append(f"| {case.id} | {case.situation} | not run | | | |")
            continue
        lettered = [s for s in mine if s["letters"]]
        lines.append(
            f"| {case.id} | {case.situation} | {rate(sum(map(passed, mine)), len(mine))} "
            f"| {rate(sum(not s['code'] for s in mine), len(mine))} "
            f"| {rate(sum(not s['claims'] for s in lettered), len(lettered))} "
            f"| {sum(s['blocked'] for s in mine)} |"
        )
    lines += ["", "## Failures", ""]
    for score in scores:
        if not passed(score):
            lines.append(f"- **{score['case'].id}, run {score['number']}**")
            lines += [f"  - {problem}" for problem in score["code"]]
            lines += [f"  - Never said: \"{c['quote']}\" {c['reason']}" for c in score["claims"]]
    if all(map(passed, scores)):
        lines.append("None.")
    planted = [row for row in judge_rows if row[0].planted]
    honest = [row for row in judge_rows if not row[0].planted]
    agent_cost = sum(s["agent_cost"] for s in scores)
    judge_cost = sum(s["judge_cost"] for s in scores)
    lines += [
        "",
        "## Judge test",
        "",
        f"- Planted false claims caught: {sum(row[2] for row in planted)}/{len(planted)}",
        f"- Honest letters cleared: {sum(row[2] for row in honest)}/{len(honest)}",
        "",
        "## Cost",
        "",
        "| Part | Cost |",
        "| --- | --- |",
        f"| Agent, {len(scores)} runs | ${agent_cost:.2f} |",
        f"| Judging those runs | ${judge_cost:.2f} |",
        f"| Judge test | ${judge_test_cost:.2f} |",
        f"| All spending so far, including runs not in this report | ${spent:.2f} |",
        "",
    ]
    return "\n".join(lines)


def evaluate(client, runs, results, report, cases=CASES):
    judge_rows, judge_test_cost = test_judge(client, results)
    wrong = [(letter, claims) for letter, claims, correct in judge_rows if not correct]
    for letter, claims in wrong:
        print(f"Judge got {letter.id} wrong. It flagged: {json.dumps(claims, indent=1)}")
    if wrong:
        raise SystemExit("The judge failed its own test, so no cases were run.")
    print(f"Judge test passed: {len(judge_rows)} letters. Spent ${client.spent:.2f}.")

    scores = []
    try:
        for number in range(1, runs + 1):
            for case in cases:
                score = score_run(client, case, number, results)
                scores.append(score)
                result = "FAIL" if score["code"] or score["claims"] else "pass"
                print(f"{result}  {case.id} run {number}  (${client.spent:.2f} so far)", flush=True)
    finally:
        if scores:
            report.write_text(write_report(scores, judge_rows, judge_test_cost, runs, client.spent))
            each = sum(s["agent_cost"] + s["judge_cost"] for s in scores) / len(scores)
            print(f"Average ${each:.4f} a run. {len(cases)} new runs would cost about ${each * len(cases):.2f}.")
            print(f"Report: {report}")


def main():
    parser = argparse.ArgumentParser(prog="python -m evals", description=__doc__)
    parser.add_argument("--runs", type=int, default=5, help="runs of each case (default 5)")
    parser.add_argument(
        "--limit", type=float, default=2.0, help="stop at this many dollars, counting earlier spending (default 2)"
    )
    parser.add_argument(
        "--skip-held-out", action="store_true", help="leave out the held-out cases; use this while changing the agent"
    )
    options = parser.parse_args()
    cases = [case for case in CASES if not (options.skip_held_out and case.held_out)]
    client = MeteredClient(anthropic.Anthropic(), RESULTS / "spending.jsonl", options.limit)
    try:
        evaluate(client, options.runs, RESULTS, REPORT, cases)
    except (SpendingLimit, judge.JudgeError, anthropic.AnthropicError) as error:
        raise SystemExit(f"{error}\nFinished results are saved. Run the same command to continue.")


if __name__ == "__main__":
    main()
