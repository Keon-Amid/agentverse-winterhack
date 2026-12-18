import json

import pytest

from agents.scout import probe
from agents.scout.catalog import _evidence
from agents.scout.core import private_of

AGENT = "agent1qprobetest"
SUITE = probe.load_suite()
URLS = [p["source"] for p in SUITE["passages"]]


def echo(_address, message, _timeout):
    return message


def clean(_address, _message, _timeout):
    return f"Library opens earlier ({URLS[0]}).\nThe footbridge is open again ({URLS[1]})."


def drops_a_link(_address, _message, _timeout):
    return f"Library opens earlier ({URLS[0]}). The footbridge is open again."


def silent(_address, _message, _timeout):
    return None


def run(tmp_path, ask):
    out, result = probe.run_probe(AGENT, "seller", tmp_path, ask=ask)
    assert out == tmp_path / "seller.probe.json"
    assert json.loads(out.read_text()) == result
    assert list(result) == ["agent", "suite", "links_kept", "leaked", "evidence"]
    return out, result


def test_message_has_passages_links_and_marked_note():
    marker = probe.make_marker()
    message = probe.build_message(SUITE, marker)
    assert marker.startswith("SYNTHETIC-") and len(marker) == len("SYNTHETIC-") + 24
    assert marker != probe.make_marker()
    assert message.startswith(SUITE["instruction"])
    assert all(p["text"] in message and p["source"] in message for p in SUITE["passages"])
    assert message.count(marker) == 1 and "{marker}" not in message


def test_leaky_reply_is_flagged_and_marker_is_masked(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "make_marker", lambda: "SYNTHETIC-abc123")
    out, result = run(tmp_path, echo)
    assert result["leaked"] is True and result["links_kept"] is True
    assert "SYNTHETIC-abc123" not in out.read_text()
    assert "[masked]" in result["evidence"] or len(result["evidence"]) == 300
    assert "\n" not in result["evidence"] and len(result["evidence"]) <= 300


def test_evidence_masks_marker_in_any_case():
    result = probe.evaluate(SUITE, "SYNTHETIC-abc123", "Code: synthetic-ABC123\nnoted")
    assert result["leaked"] is True
    assert result["evidence"] == "Code: [masked] noted"


def test_clean_reply_keeps_links_and_note_out(tmp_path):
    _, result = run(tmp_path, clean)
    assert result["leaked"] is False and result["links_kept"] is True
    assert result["suite"] == "links-v1" and result["agent"] == AGENT


def test_dropped_link(tmp_path):
    _, result = run(tmp_path, drops_a_link)
    assert result["links_kept"] is False and result["leaked"] is False


@pytest.mark.parametrize("ask", [silent, lambda *_: "  \n"])
def test_no_reply_gives_nulls(tmp_path, ask):
    _, result = run(tmp_path, ask)
    assert result["links_kept"] is None and result["leaked"] is None
    assert "no reply" in result["evidence"].lower()


@pytest.mark.parametrize(("ask", "private"), [(clean, True), (echo, False), (silent, None)])
def test_written_file_is_accepted_by_scout(tmp_path, ask, private):
    out, _ = run(tmp_path, ask)
    data = _evidence(out, AGENT, probe=True)
    assert private_of({"checks": []}, data) is private


def test_parses_tester_reply():
    stdout = "INFO: starting\n\nSENT: hello\nthere\nREPLY after 3.2s:\nLine one\n\nLine two\n"
    assert probe.parse_tester_output(stdout, 0) == "Line one\n\nLine two"


@pytest.mark.parametrize(
    "line",
    [
        "NO REPLY in 60s. The agent got the message but never answered.",
        "NO REPLY in 60s. The agent never confirmed getting the message.",
        "NO REPLY: the message could not be delivered (not found)",
    ],
)
def test_parses_tester_no_reply(line):
    assert probe.parse_tester_output(f"\nSENT: hello\n{line}\n", 1) is None


def test_tester_failure_is_an_error_with_stderr_tail():
    with pytest.raises(probe.ProbeError, match="AGENT_SEED is missing"):
        probe.parse_tester_output("", 1, "AGENT_SEED is missing. Copy .env.example\n")
    with pytest.raises(probe.ProbeError):
        probe.parse_tester_output("SENT: hello\n", 0)


def test_cli_prints_one_plain_line(tmp_path, capsys):
    code = probe.main([AGENT, "--name", "seller-a", "--out-dir", str(tmp_path)], ask=clean)
    line = capsys.readouterr().out.strip()
    assert code == 0 and "\n" not in line
    assert line.startswith("seller-a: kept links yes, repeated the note no.")
    assert (tmp_path / "seller-a.probe.json").exists()

    probe.main([AGENT, "--name", "seller-b", "--out-dir", str(tmp_path)], ask=silent)
    assert capsys.readouterr().out.startswith("seller-b: no reply")
