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
