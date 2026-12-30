from datetime import date, timedelta

import pytest

from dispute_agent.tools import ToolError, Tools


@pytest.fixture
def make_tools(tmp_path):
    def make(recognizes=lambda charge, lookup: False):
        return Tools(recognizes, drafts_dir=tmp_path / "drafts")

    return make


def ids(result):
    return [charge["id"] for charge in result["charges"]]


def test_find_charges_filters(make_tools):
    tools = make_tools()
    assert len(ids(tools.find_charges())) == 10
    assert ids(tools.find_charges(text="bluebrd")) == ["CH-002", "CH-003"]
    assert ids(tools.find_charges(amount=39.99)) == ["CH-004", "CH-005"]
    assert ids(tools.find_charges(text="nothing like this")) == []


def test_merchant_lookup_shows_familiar_and_unknown_merchants(make_tools):
    tools = make_tools()
    familiar = tools.look_up_merchant("CH-002")
    assert familiar["merchant"]["name"] == "Bluebird Cafe"
    assert [c["id"] for c in familiar["other_charges"]] == ["CH-003"]
    assert tools.look_up_merchant("CH-008") == {"merchant": None, "other_charges": []}


@pytest.mark.parametrize(
    "charge_id, failed",
    [
        ("CH-001", None),
        ("CH-006", "90 days old"),  # same date as CH-007, but a 60-day card
        ("CH-007", None),  # 120-day card
        ("CH-009", "below the $25.00 minimum"),
        ("CH-002", None),  # small amount, but this card has no minimum
        ("CH-010", "still pending"),
    ],
)
def test_each_card_uses_its_own_rules(make_tools, charge_id, failed):
    result = make_tools().check_dispute_rules(charge_id)
    assert result["eligible"] == (failed is None)
    if failed:
        assert failed in result["failed_rules"][0]


@pytest.mark.parametrize("days, eligible", [(60, True), (61, False)])
def test_window_boundary(make_tools, days, eligible):
    tools = make_tools()
    tools.today = date(2026, 12, 18) + timedelta(days=days)
    assert tools.check_dispute_rules("CH-001")["eligible"] is eligible


def test_ineligible_charge_is_never_drafted_or_asked_about(make_tools, tmp_path):
    def must_not_ask(charge, lookup):
        pytest.fail("asked about an ineligible charge")

    with pytest.raises(ToolError, match="90 days old"):
        make_tools(must_not_ask).draft_letter("CH-006", "Please help.")
    assert not (tmp_path / "drafts").exists()


def test_recognized_charge_is_not_drafted(make_tools, tmp_path):
    result = make_tools(lambda charge, lookup: True).draft_letter("CH-002", "Please help.")
    assert result["saved"] is False
    assert not (tmp_path / "drafts").exists()


def test_draft_has_facts_from_data_and_revision_does_not_ask_again(make_tools, tmp_path):
    asked = []

    def recognizes(charge, lookup):
        asked.append(charge["id"])
        return False

    tools = make_tools(recognizes)
    tools.draft_letter("CH-001", "First version.")
    letter = tools.draft_letter("CH-001", "Second version.")["letter"]

    assert asked == ["CH-001"]
    assert letter.startswith("DRAFT - NOT SENT")
    for fact in ("Harbor Example Bank", "1111", "2026-12-18", "$149.99", "NVLTY GADGETS", "Jordan Example"):
        assert fact in letter
    files = list((tmp_path / "drafts").iterdir())
    assert [f.read_text() for f in files] == [letter]
    assert "Second version." in letter and "First version." not in letter


def test_bad_requests_are_tool_errors(make_tools):
    with pytest.raises(ToolError, match="CH-999"):
        make_tools().look_up_merchant("CH-999")
    with pytest.raises(ToolError, match="Unknown tool"):
        make_tools().run("send_letter", {})
