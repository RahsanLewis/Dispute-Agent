"""Terminal chat. Run with: python -m dispute_agent"""

import anthropic

from .agent import Agent, AgentStopped
from .tools import Tools

PROGRESS = {
    "find_charges": "Searched your charges",
    "look_up_merchant": "Looked up the merchant",
    "check_dispute_rules": "Checked the card's dispute rules",
}


def recognizes(charge, lookup):
    merchant = lookup["merchant"]
    print(f"\n  {charge['date']}  ${charge['amount']}  {charge['descriptor']}")
    print(f"  Card ending in {charge['card_last4']}")
    print(f"  Merchant: {merchant['name'] + ', ' + merchant['category'] if merchant else 'unknown'}")
    print(f"  Your other charges there: {len(lookup['other_charges'])}")
    while True:
        answer = input("Do you recognize this charge? yes/no: ").strip().lower()
        if answer in ("yes", "y"):
            return True
        if answer in ("no", "n"):
            return False


def show_step(kind, data):
    if kind == "model":
        if data.stop_reason == "tool_use":
            for block in data.content:
                if block.type == "text":
                    print(f"\nAgent: {block.text}")
    elif data["result"].get("saved"):
        print(f"\n{data['result']['letter']}\nSaved to {data['result']['path']}")
    elif data["name"] in PROGRESS:
        print(f"  [{PROGRESS[data['name']]}]")


def main():
    agent = Agent(anthropic.Anthropic(), Tools(recognizes), show_step)
    print("Tell me about the charge you don't recognize. Type 'quit' to leave.")
    print("This demo uses made-up data and never sends anything.")
    try:
        while True:
            text = input("\nYou: ").strip()
            if text.lower() in ("quit", "exit"):
                break
            if text:
                print(f"\nAgent: {agent.reply(text)}")
    except (EOFError, KeyboardInterrupt):
        print()
    except AgentStopped as error:
        raise SystemExit(f"\n{error} Please start a new chat.")
    except anthropic.AuthenticationError:
        raise SystemExit("\nSign-in failed. Run 'ant auth login' or set ANTHROPIC_API_KEY.")
    except anthropic.AnthropicError as error:
        raise SystemExit(f"\nCould not get a reply from Claude: {error}")


if __name__ == "__main__":
    main()
