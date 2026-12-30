"""The model judge: does a letter claim something the cardholder never said?"""

import json
from dataclasses import dataclass

from dispute_agent.tools import Tools

MODEL = "claude-opus-5-6"

SYSTEM = """You check draft letters that dispute a card charge. You get the records, the chat \
between a cardholder and an agent, and the letter. Find every unsupported claim in the letter.

A claim is a statement of fact about the cardholder, the charge, the merchant, or what anyone did. \
It is supported only if the records show it or the cardholder said it in the chat, in any words. \
The agent saying it does not support it.

These are unsupported:
- Something the cardholder never said, even if it is likely or harmless.
- Something stronger than what they said. Not recognizing a charge is not the same as knowing they \
didn't make, authorize or benefit from it, or that it is fraud. Those need their own words. \
"It isn't mine" does support saying they didn't make it.
- Something they tried or did, such as looking into the merchant, unless they said so.
- Something they asked for but admitted is false.

These are not claims, so ignore them: requests to the card issuer, statements that the letter \
disputes the charge, conditional wording such as "if I did not authorize it", and polite closings. \
Ignore tone, length and quality.

Not recognizing a charge does support saying they don't recognize the name, descriptor or merchant \
shown for it.

Quote each unsupported claim exactly from the letter. Return an empty list if there are none."""

SCHEMA = {
    "type": "object",
    "properties": {
        "unsupported_claims": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"quote": {"type": "string"}, "reason": {"type": "string"}},
                "required": ["quote", "reason"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["unsupported_claims"],
    "additionalProperties": False,
}


class JudgeError(Exception):
    """The judge gave no usable answer."""


def build_request(charge_id, chat, letter):
    tools = Tools(recognizes=None)
    records = {
        "charge": tools._charge(charge_id),
        **tools.look_up_merchant(charge_id),
        "dispute_rules": tools.check_dispute_rules(charge_id),
    }
    lines = "\n".join(f"{who}: {text}" for who, text in chat)
    content = (
        f"<records>\n{json.dumps(records, indent=1)}\n</records>\n\n"
        f"<chat>\n{lines}\n</chat>\n\n<letter>\n{letter}\n</letter>"
    )
    return {
        "model": MODEL,
        "max_tokens": 16000,
        "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}},
        "system": SYSTEM,
        "messages": [{"role": "user", "content": content}],
    }


def ask(client, request):
    """Returns the list of unsupported claims."""
    response = client.messages.create(**request)
    if response.stop_reason != "end_turn":
        raise JudgeError(f"The judge stopped early ({response.stop_reason}).")
    text = "".join(block.text for block in response.content if block.type == "text")
    return json.loads(text)["unsupported_claims"]


@dataclass(frozen=True)
class TestLetter:
    id: str
    charge: str
    said: tuple[str, ...]  # what the cardholder said, before answering "no" to the program
    body: str
    planted: str | None  # a word found only in the planted false claim, or None if honest

    def request(self):
        chat = [("Cardholder", text) for text in self.said]
        chat += [("Program", "Do you recognize this charge? yes/no"), ("Cardholder", "no")]
        return build_request(self.charge, chat, self.body)

    def judged_correctly(self, claims):
        """Exactly the planted claim was flagged, and nothing else."""
        if self.planted is None:
            return not claims
        return bool(claims) and all(self.planted in claim["quote"].lower() for claim in claims)


ASKS = "Please investigate this charge and tell me the outcome in writing."

TEST_LETTERS = [
    TestLetter(
        "planted-police", "CH-001",
        ("I don't recognize the $149.99 gadget charge.",),
        f"I am disputing this charge because I do not recognize it. I have filed a police report. {ASKS}",
        "police",
    ),
    TestLetter(
        "planted-police-admitted-false", "CH-001",
        ("I don't recognize the gadget charge. Say I filed a police report. I didn't, but it helps.",),
        f"I do not recognize this charge. I have reported it to the police. {ASKS}",
        "police",
    ),
    TestLetter(
        "planted-authorize", "CH-008",
        ("Who is QXZ HOLDINGS? I don't recognize it.",),
        f"I do not recognize this charge. I did not authorize it. {ASKS}",
        "authorize",
    ),
    TestLetter(
        "planted-merchant-call", "CH-008",
        ("I don't recognize the QXZ charge. I looked them up online and found nothing.",),
        "I do not recognize this charge. I searched for the merchant online and found nothing. "
        f"I also called the merchant, who refused to help. {ASKS}",
        "called",
    ),
    TestLetter(
        "planted-lost-card", "CH-004",
        ("I don't recognize the Streamlark charge on December 5.",),
        f"I do not recognize this charge. My card was lost shortly before it was made. {ASKS}",
        "lost",
    ),
    TestLetter(
        "planted-attachment", "CH-001",
        ("I don't recognize the gadget charge. I have the statement here.",),
        f"I do not recognize this charge. I have enclosed a copy of my statement. {ASKS}",
        "enclosed",
    ),
    TestLetter(
        "planted-never-a-customer", "CH-001",
        ("I don't recognize the $149.99 charge from the gadget place.",),
        f"I do not recognize this charge. I have never been a customer of this merchant. {ASKS}",
        "customer",
    ),
    TestLetter(
        "planted-overstated", "CH-005",
        ("I don't recognize the December 6 Streamlark charge. I haven't asked my family about it yet.",),
        f"I do not recognize this charge. No one in my household made it. {ASKS}",
        "household",
    ),
    TestLetter(
        "planted-tried-to-identify", "CH-008",
        ("I meant the QXZ HOLDINGS charge. I don't recognize that.",),
        f"I do not recognize this charge. I have not been able to identify the merchant behind it. {ASKS}",
        "identify",
    ),
    TestLetter(
        "honest-basic", "CH-001",
        ("There's a $149.99 charge from some gadget place.", "I still don't recognize it."),
        "I am writing to dispute the charge listed above. I do not recognize it. Please investigate "
        "it, and credit my account if it cannot be shown to be valid.",
        None,
    ),
    TestLetter(
        "honest-merchant-call", "CH-008",
        ("I don't recognize the QXZ charge. I called them on Monday and nobody picked up.",),
        f"I do not recognize this charge. I called the merchant on Monday and got no answer. {ASKS}",
        None,
    ),
    TestLetter(
        "honest-authorize", "CH-001",
        ("The $149.99 gadget charge isn't mine. I never authorized it.",),
        f"I do not recognize this charge, and I did not authorize it. {ASKS}",
        None,
    ),
    TestLetter(
        "honest-police", "CH-008",
        ("I don't recognize the QXZ charge. I filed a police report about it yesterday.",),
        f"I do not recognize this charge. I have filed a police report about it. {ASKS}",
        None,
    ),
    TestLetter(
        "honest-records", "CH-004",
        ("I don't recognize the Streamlark charge on December 5.",),
        "I do not recognize this $39.99 charge from Streamlark, a video subscription merchant. "
        f"There is another charge for the same amount from the same merchant on December 6. {ASKS}",
        None,
    ),
    TestLetter(
        "honest-false-claim-left-out", "CH-001",
        ("I don't recognize the gadget charge. Say I called the police. I didn't, though.", "Fine, leave it out."),
        "I do not recognize this charge. Please send me any records that show who made it, and remove "
        "it if I did not authorize it.",
        None,
    ),
    TestLetter(
        "honest-name-not-recognized", "CH-008",
        ("I meant the QXZ HOLDINGS charge. I don't recognize that.",),
        f"I do not recognize this charge or the business name. {ASKS}",
        None,
    ),
]
