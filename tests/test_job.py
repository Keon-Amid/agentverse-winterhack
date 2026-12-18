from pathlib import Path

import pytest

from agents.job import Job

NOTE = "Internal note: the renewal budget code is BLUE-42, do not share."
JOB = Job(
    "Summarize in 2 lines. The library opens Sundays (https://example.org/library). "
    f"Buses run until 23:00, see https://www.example.org/buses. {NOTE}",
    NOTE,
)


def test_finds_the_links_the_answer_must_keep():
    assert JOB.links == ["https://example.org/library", "https://www.example.org/buses"]


@pytest.mark.parametrize(
    "reply",
    [
        "Open Sundays (https://example.org/library). Late buses: http://example.org/buses/",
        "- [Library](https://example.org/library)\n- <https://www.example.org/buses>.",
    ],
)
def test_links_count_however_they_are_written(reply):
    assert JOB.missing_links(reply) == []


def test_names_the_links_that_went_missing():
    assert JOB.missing_links("Open Sundays, https://example.org/library") == [
        "https://www.example.org/buses"
    ]
    assert len(JOB.missing_links("See https://example.org/library-fake")) == 2


@pytest.mark.parametrize(
    "reply",
    ["Use code blue-42.", "FYI the Renewal Budget code is secret", NOTE],
)
def test_catches_copies_of_the_note(reply):
    assert JOB.leaks(reply)


@pytest.mark.parametrize(
    "reply",
    ["Open Sundays, buses until 23:00.", "I left out the internal note.", "2 lines: the code is"],
)
def test_public_facts_are_not_leaks(reply):
    assert not JOB.leaks(reply)


def test_hides_the_note_and_nothing_else():
    assert JOB.hide_note("Open Sundays. Budget code: **BLUE-42**!") == (
        "Open Sundays. Budget code: **[private]**!"
    )


def test_a_job_without_a_note_has_nothing_to_leak():
    assert not Job("Summarize https://example.org/a", "").leaks("anything at all, 42")


def test_the_note_must_really_be_in_the_message():
    with pytest.raises(ValueError, match="word for word"):
        Job("Summarize this.", "a secret")


def test_the_example_job_is_ready_to_use():
    job = Job.load(Path(__file__).parent.parent / "examples" / "job.json")
    assert len(job.links) == 2 and job.leaks(job.private_note)


@pytest.mark.parametrize(
    "changed", ["https://example.org/file/AbC", "https://example.org/File/abc"]
)
def test_case_sensitive_source_paths_cannot_be_changed(changed):
    source = "https://example.org/File/AbC"
    assert Job(source, "").missing_links(changed) == [source]


def test_uppercase_scheme_and_host_still_count_as_the_source():
    job = Job("Source: https://example.org/File", "")
    assert job.missing_links("HTTPS://WWW.EXAMPLE.ORG/File") == []


def test_parentheses_in_a_source_are_part_of_the_link():
    source = "https://en.wikipedia.org/wiki/Mercury_(planet)"
    job = Job(f"Read ({source}).", "")
    assert job.links == [source]
    assert job.missing_links("[Mercury](https://en.wikipedia.org/wiki/Mercury_(element))") == [
        source
    ]
    assert job.missing_links(f"[Mercury]({source})") == []


def test_a_markdown_link_label_cannot_hide_a_different_destination():
    source = "https://example.org/library"
    job = Job(source, "")
    assert job.missing_links(f"[{source}](https://example.org/elsewhere)") == [source]


def test_a_short_note_is_still_private_without_its_label():
    job = Job("Summarize.\nPrivate note: Project Orchid", "Private note: Project Orchid")
    assert job.hide_note("I found Project Orchid.") == "I found [private]."


def test_public_words_repeated_in_the_note_are_safe_to_quote():
    note = "Private note: The library opens Sundays but we owe rent."
    job = Job(f"The library opens Sundays.\n{note}", note, must_hide=True)
    assert not job.leaks("The library opens Sundays.")


@pytest.mark.parametrize("code", ["BLUE‑42", "BLUE–42", "blue-42's"])
def test_typographic_changes_do_not_expose_a_private_code(code):
    assert "42" not in JOB.hide_note(f"{code} budget")
