"""The guards of conftest.py (ADR-0012): a test that reaches an unregistered
URL fails, and a test that logs a secret or an email fails."""

import pathlib

pytest_plugins = ["pytester"]

_CONFTEST = pathlib.Path(__file__).with_name("conftest.py")


def _run(pytester, capsys, body: str):
    pytester.makeconftest(_CONFTEST.read_text(encoding="utf-8"))
    pytester.makepyfile(test_inner=body)
    result = pytester.runpytest_inprocess("-p", "no:cacheprovider")
    # The inner run echoes its report, which holds the fake secrets on
    # purpose. Drop it here so the outer log check does not see it; this is
    # the one place that reads capsys instead of `out`.
    capsys.readouterr()
    return result


def test_guard_real_http_call_fails(pytester, capsys):
    result = _run(pytester, capsys, """
import requests

def test_reaches_network():
    try:
        requests.get("https://api.github.com/repos/org/repo/pulls")
    except requests.ConnectionError:
        pass
""")
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*real HTTP call attempted*"])


def test_guard_email_in_log_fails(pytester, capsys):
    result = _run(pytester, capsys, """
def test_logs_email():
    print("DM to jane.doe@example.com")
""")
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*email in the log*"])


def test_guard_webhook_in_log_fails(pytester, capsys):
    result = _run(pytester, capsys, """
from conftest import CHANNEL

def test_logs_webhook():
    print(CHANNEL)
""")
    result.assert_outcomes(passed=1, errors=1)
    result.stdout.fnmatch_lines(["*secret in the log*"])
