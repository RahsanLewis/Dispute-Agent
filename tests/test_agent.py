import json
from types import SimpleNamespace as Obj

import pytest

from dispute_agent.agent import MAX_STEPS, Agent, AgentStopped
from dispute_agent.tools import Tools


def says(text, stop_reason="end_turn"):
    return Obj(stop_reason=stop_reason, content=[Obj(type="text", text=text)])


def calls(*requests, stop_reason="tool_use"):
    blocks = [
        Obj(type="tool_use", id=f"call-{i}", name=name, input=arguments)
        for i, (name, arguments) in enumerate(requests)
    ]
    return Obj(stop_reason=stop_reason, content=blocks)


class ScriptedClient:
    """Stands in for the Anthropic client and plays back fixed replies."""

    def __init__(self, replies):
        self._replies = iter(replies)
        self.requests = []
        self.messages = self

    def create(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        return next(self._replies)


def make_agent(tmp_path, replies):
    client = ScriptedClient(replies)
    steps = []
    tools = Tools(lambda charge, lookup: False, drafts_dir=tmp_path / "drafts")
    return Agent(client, tools, lambda kind, data: steps.append((kind, data))), client, steps


def test_runs_tools_returns_results_together_and_reports_every_step(tmp_path):
    agent, client, steps = make_agent(
        tmp_path,
        [
            calls(("look_up_merchant", {"charge_id": "CH-001"}), ("check_dispute_rules", {"charge_id": "CH-001"})),
            says("Done."),
        ],
    )
    assert agent.reply("What is this charge?") == "Done."
    results = client.requests[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["call-0", "call-1"]
    assert json.loads(results[1]["content"])["eligible"] is True
    assert [kind for kind, _ in steps] == ["model", "tool", "tool", "model"]


def test_conversation_history_is_kept(tmp_path):
    agent, client, _ = make_agent(tmp_path, [says("Which one?"), says("Got it.")])
    agent.reply("A strange charge")
    agent.reply("The first one")
    assert [m["role"] for m in client.requests[1]["messages"]] == ["user", "assistant", "user"]


def test_tool_error_goes_back_to_the_model(tmp_path):
    agent, client, _ = make_agent(
        tmp_path, [calls(("look_up_merchant", {"charge_id": "CH-999"})), says("Not found.")]
    )
    assert agent.reply("Look up CH-999") == "Not found."
    result = client.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "CH-999" in result["content"]


def test_stops_at_the_step_cap(tmp_path):
    agent, client, _ = make_agent(tmp_path, [calls(("find_charges", {}))] * (MAX_STEPS + 1))
    assert "stopped after" in agent.reply("Loop forever")
    assert len(client.requests) == MAX_STEPS


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_cut_off_or_refused_reply_runs_no_tools(tmp_path, stop_reason):
    draft = ("draft_letter", {"charge_id": "CH-001", "body": "Half a let"})
    agent, _, steps = make_agent(tmp_path, [calls(draft, stop_reason=stop_reason)])
    with pytest.raises(AgentStopped, match=stop_reason):
        agent.reply("Draft it")
    assert [kind for kind, _ in steps] == ["model"]
    assert not (tmp_path / "drafts").exists()
