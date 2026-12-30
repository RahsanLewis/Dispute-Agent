# AI Dispute Agent

An AI agent that helps a cardholder dispute a charge they don't recognize. In a terminal chat, it finds the charge, looks up the merchant, checks the card's dispute rules, and drafts a letter for the cardholder to review.

- **It never sends anything.** It has no tool that can. The cardholder reviews and sends the letter.
- **All data is made up.** The people, cards, merchants and dispute rules in `data/` are invented. The rules aren't legal advice.

## Set up

Needs Python 3.10 or later and paid access to the Claude API.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

## Run

```bash
python -m dispute_agent
```

Try one of these:

- "There's a $149.99 charge from some gadget place." This can be disputed.
- "What is SQ *BLUEBRD?" This is a familiar cafe under an odd name.
- "I don't recognize a 39.99 charge." Two charges match.
- "The Trailpost charge on card 1111 isn't mine." This is too old to dispute.
- "Who is QXZ HOLDINGS?" The merchant is unknown.

Drafts are saved in `drafts/`, which Git ignores. What you type and the charge details the agent looks up are sent to the Claude API.

## How it works

| File | What it does |
| --- | --- |
| `dispute_agent/__main__.py` | The terminal chat and the "Do you recognize this charge?" question |
| `dispute_agent/agent.py` | The model name, instructions and loop, capped at 10 model calls per message |
| `dispute_agent/tools.py` | The four tools and the checks before a draft is saved |
| `data/` | Made-up cards, charges and merchants |

Code, not the model, decides whether a letter can be saved. The charge must meet its card's dispute rules, and the cardholder must answer "no" when the program asks if they recognize it.

Every model reply and tool result passes through the `on_step` function given to `Agent`. It prints progress today, and it's the place to add tracing later.

The data has its own fixed "today" in `data/cards.json`, so the examples keep working as time passes. See [GLOSSARY.md](GLOSSARY.md) for the terms used.

## Test

```bash
python -m pytest
```

The tests use a scripted stand-in for the model, so they're free and work offline.
