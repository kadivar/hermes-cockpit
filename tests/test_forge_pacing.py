"""GitHub's secondary rate limit refuses a burst with a 403; the forge waits and asks again."""
import subprocess

from cockpitlib.errors import CockpitError
from cockpitlib.forge import Forge

REFUSED = ("gh: ... For more on scraping GitHub and how it may affect your rights, please review our Terms of Service "
           "(HTTP 403)")


def _forge(answers, waits):
    calls = []

    def runner(argv, **_kwargs):
        calls.append(argv)
        code, out, err = answers[min(len(calls), len(answers)) - 1]
        return subprocess.CompletedProcess(argv, code, out, err)

    forge = Forge({"github_org": "acme"}, runner=runner)
    forge.pause = waits.append
    return forge, calls


def test_a_refused_burst_is_asked_again_after_a_wait_and_then_answers():
    waits = []
    forge, calls = _forge([(1, "", REFUSED), (1, "", "You have exceeded a secondary rate limit (HTTP 403)"), (0, '{"state": "open"}', "")], waits)
    assert forge.get("repos/acme/api/pulls/1") == {"state": "open"}
    assert len(calls) == 3 and waits == [3, 8]


def test_a_burst_refused_every_time_fails_with_githubs_words_and_another_403_is_not_retried():
    waits = []
    forge, calls = _forge([(1, "", REFUSED)], waits)
    try:
        forge.get("repos/acme/api/pulls/1")
    except CockpitError as exc:
        assert "scraping GitHub" in str(exc)
    else:
        raise AssertionError("a burst refused four times must fail")
    assert len(calls) == 4 and waits == [3, 8, 20]
    waits = []
    forge, calls = _forge([(1, "", "Resource not accessible by integration (HTTP 403)")], waits)
    try:
        forge.get_if_changed("repos/acme/api/pulls/1")
    except CockpitError:
        pass
    assert len(calls) == 1 and waits == []
