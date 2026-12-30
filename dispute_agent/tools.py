"""The four tools the model can call. None of them can send anything."""

import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parent.parent


def _schema(name, description, properties, required):
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
    }


_CHARGE_ID = {"type": "string", "description": "A charge ID from find_charges, such as CH-001."}

SCHEMAS = [
    _schema(
        "find_charges",
        "List the cardholder's charges. Filters are optional; with none, every charge is returned.",
        {
            "text": {"type": "string", "description": "Text contained in the statement descriptor."},
            "amount": {"type": "number", "description": "Exact amount in dollars."},
        },
        [],
    ),
    _schema(
        "look_up_merchant",
        "Find the merchant behind a charge, and the cardholder's other charges there.",
        {"charge_id": _CHARGE_ID},
        ["charge_id"],
    ),
    _schema(
        "check_dispute_rules",
        "Check a charge against the dispute rules of the card it was made on.",
        {"charge_id": _CHARGE_ID},
        ["charge_id"],
    ),
    _schema(
        "draft_letter",
        "Save and display a draft letter, or replace the current draft for the same charge. "
        "The program asks the cardholder whether they recognize the charge before the first draft. "
        "It adds the heading, date, charge details, greeting and signature.",
        {
            "charge_id": _CHARGE_ID,
            "body": {"type": "string", "description": "Only the letter's body paragraphs."},
        },
        ["charge_id", "body"],
    ),
]


class ToolError(Exception):
    """A problem the model can read and correct."""


class Tools:
    def __init__(self, recognizes, data_dir=ROOT / "data", drafts_dir=ROOT / "drafts"):
        """recognizes(charge, lookup) asks the cardholder and returns True or False."""
        cards = json.loads((data_dir / "cards.json").read_text())
        self.today = date.fromisoformat(cards["today"])
        self.cardholder = cards["cardholder"]
        self._cards = {card["last4"]: card for card in cards["cards"]}
        self._charges = json.loads((data_dir / "charges.json").read_text())
        self._merchants = json.loads((data_dir / "merchants.json").read_text())
        self._recognizes = recognizes
        self._drafts_dir = drafts_dir
        self._drafts = {}  # charge ID -> file, once confirmed as unrecognized

    def run(self, name, arguments):
        if name not in {schema["name"] for schema in SCHEMAS}:
            raise ToolError(f"Unknown tool: {name}")
        return getattr(self, name)(**arguments)

    def find_charges(self, text="", amount=None):
        return {
            "charges": [
                charge
                for charge in self._charges
                if text.lower() in charge["descriptor"].lower()
                and (amount is None or Decimal(str(amount)) == Decimal(charge["amount"]))
            ]
        }

    def look_up_merchant(self, charge_id):
        charge = self._charge(charge_id)
        for merchant in self._merchants:
            prefix = merchant["descriptor"]
            if charge["descriptor"].startswith(prefix):
                others = [
                    other
                    for other in self._charges
                    if other["descriptor"].startswith(prefix) and other["id"] != charge_id
                ]
                return {"merchant": merchant, "other_charges": others}
        return {"merchant": None, "other_charges": []}

    def check_dispute_rules(self, charge_id):
        charge = self._charge(charge_id)
        card = self._cards[charge["card_last4"]]
        rules = card["rules"]
        age = (self.today - date.fromisoformat(charge["date"])).days
        failed = []
        if charge["status"] != "posted":
            failed.append("The charge is still pending. Only posted charges can be disputed.")
        if age > rules["window_days"]:
            failed.append(f"The charge is {age} days old. The limit is {rules['window_days']} days.")
        if Decimal(charge["amount"]) < Decimal(rules["minimum_amount"]):
            failed.append(f"The amount is below the ${rules['minimum_amount']} minimum.")
        return {
            "eligible": not failed,
            "failed_rules": failed,
            "card": card["name"],
            "issuer": card["issuer"],
            "rules": rules,
        }

    def draft_letter(self, charge_id, body):
        charge = self._charge(charge_id)
        check = self.check_dispute_rules(charge_id)
        if not check["eligible"]:
            raise ToolError("No letter was drafted. " + " ".join(check["failed_rules"]))
        if charge_id not in self._drafts:
            if self._recognizes(charge, self.look_up_merchant(charge_id)):
                return {"saved": False, "reason": "The cardholder now recognizes this charge."}
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            self._drafts[charge_id] = self._drafts_dir / f"{charge_id}-{stamp}.txt"

        letter = f"""DRAFT - NOT SENT - REVIEW BEFORE USE

{self.today:%B %d, %Y}

{check["issuer"]}

Re: Disputed charge
Card: {check["card"]} ending in {charge["card_last4"]}
Charge date: {charge["date"]}
Amount: ${charge["amount"]}
Descriptor: {charge["descriptor"]}

To whom it may concern:

{body.strip()}

Sincerely,
{self.cardholder}
"""
        path = self._drafts[charge_id]
        path.parent.mkdir(exist_ok=True)
        path.write_text(letter)
        return {"saved": True, "path": str(path), "letter": letter}

    def _charge(self, charge_id):
        for charge in self._charges:
            if charge["id"] == charge_id:
                return charge
        raise ToolError(f"No charge has the ID {charge_id}. Use find_charges to get valid IDs.")
