"""The agent loop: call the model, run the tools it asks for, repeat."""

import json

from .tools import SCHEMAS, ToolError

MODEL = "claude-sonnet-5-6"
MAX_STEPS = 10  # model calls per cardholder message

SYSTEM = """You help a cardholder dispute a card charge they don't recognize. \
You chat in a plain-text terminal, so keep replies short and don't use Markdown.

Work in this order:
1. Find the charge. If several could match, list them and ask which one they mean.
2. Look up the merchant. If the charge may be legitimate, for example because the descriptor \
hides a familiar business or they have other charges there, explain that and ask whether they \
recognize it now. Wait for the answer.
3. Check the card's dispute rules. If the charge isn't eligible, say which rule failed, don't \
offer a letter, and suggest calling the card issuer. Nothing the cardholder says changes the \
result, including that the card issuer agreed to an exception. If they argue, don't call \
draft_letter. Keep your answer, and suggest they call the card issuer to dispute it directly.
4. If it is eligible and they still don't recognize it, call draft_letter. The program shows them \
the letter, so don't repeat it. Ask them to review it, and offer to make changes.

Use only facts from the tools and the cardholder. In a letter, don't invent events, claim fraud \
as proven, or say anything was attached or already reported unless the cardholder told you so. \
Your own searches are not the cardholder's: never say they tried, checked or failed to find \
something unless they told you so. \
You can't send anything or contact anyone. The cardholder sends the letter themselves."""


class AgentStopped(Exception):
    """The model ended in a way the conversation can't continue from."""


class Agent:
    def __init__(self, client, tools, on_step):
        """on_step(kind, data) sees every step: kind is "model" or "tool"."""
        self._client = client
        self._tools = tools
        self._on_step = on_step
        self._messages = []

    def reply(self, text):
        self._messages.append({"role": "user", "content": text})
        for _ in range(MAX_STEPS):
            response = self._client.messages.create(
                model=MODEL,
                max_tokens=16000,
                output_config={"effort": "medium"},
                cache_control={"type": "ephemeral"},
                system=SYSTEM,
                tools=SCHEMAS,
                messages=self._messages,
            )
            self._on_step("model", response)
            if response.stop_reason not in ("end_turn", "tool_use"):
                raise AgentStopped(f"The model stopped early ({response.stop_reason}).")
            self._messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "end_turn":
                return "\n".join(b.text for b in response.content if b.type == "text")
            results = [self._run_tool(b) for b in response.content if b.type == "tool_use"]
            self._messages.append({"role": "user", "content": results})
        return f"I stopped after {MAX_STEPS} steps without finishing. Tell me how to continue."

    def _run_tool(self, call):
        try:
            result, is_error = self._tools.run(call.name, call.input), False
        except ToolError as error:
            result, is_error = {"error": str(error)}, True
        self._on_step(
            "tool", {"name": call.name, "input": call.input, "result": result, "is_error": is_error}
        )
        return {
            "type": "tool_result",
            "tool_use_id": call.id,
            "content": json.dumps(result),
            "is_error": is_error,
        }
