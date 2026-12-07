"""Registry defaults and fallbacks (PRD section 6), which serve BR-007,
BR-008 and BR-009: missing file, invalid timezone, non-positive numbers,
`repos` that is not a map, keys that are not owner/name."""

from zoneinfo import ZoneInfo

import pytest

import registry

DEFAULT_TZ = "America/Sao_Paulo"


def _load(tmp_path, text: str | None, current: str = "org/repo"):
    # Relative path (the cwd is tmp_path): the absolute temp dir name looks
    # like an email to the log check.
    if text is not None:
        (tmp_path / "repos.yml").write_text(text, encoding="utf-8")
    return registry.load("repos.yml", current)


def test_br007_registry_missing_file_uses_current_repo_only(tmp_path, out):
    reg = _load(tmp_path, None)
    assert reg.repos == {"org/repo": ""}
    assert reg.timezone.key == DEFAULT_TZ
    assert (reg.backlog_threshold, reg.stale_days) == (25, 7)
    assert "using org/repo only" in out.text()


def test_br007_registry_missing_file_and_no_repo_is_empty(tmp_path, out):
    reg = _load(tmp_path, None, current="")
    assert reg.repos == {}
    assert "no repo to read" in out.text()


def test_br007_registry_empty_file_gives_defaults(tmp_path):
    reg = _load(tmp_path, "")
    assert reg.repos == {}
    assert (reg.backlog_threshold, reg.stale_days) == (25, 7)
    assert reg.timezone.key == DEFAULT_TZ


def test_br007_registry_yaml_not_a_map_gives_defaults(tmp_path, out):
    reg = _load(tmp_path, "- org/repo\n- org/api\n")
    assert reg.repos == {}
    assert (reg.backlog_threshold, reg.stale_days) == (25, 7)
    assert "is not a map" in out.text()


@pytest.mark.parametrize("value", ["Mars/Olympus", "''", "42", "[a]"])
def test_br009_registry_invalid_timezone_falls_back(tmp_path, out, value):
    reg = _load(tmp_path, f"timezone: {value}\n")
    assert reg.timezone == ZoneInfo(DEFAULT_TZ)
    assert "timezone" in out.text() and "not valid" in out.text()


def test_br009_registry_valid_timezone_is_kept(tmp_path, out):
    reg = _load(tmp_path, "timezone: UTC\n")
    assert reg.timezone.key == "UTC"
    assert "not valid" not in out.text()


@pytest.mark.parametrize("key,attr,default", [
    ("backlog_threshold", "backlog_threshold", 25),
    ("stale_days", "stale_days", 7),
])
@pytest.mark.parametrize("value", ["0", "-3", "true", "false", "'5'", "2.5"])
def test_br008_registry_invalid_number_falls_back(tmp_path, out, key, attr,
                                                 default, value):
    reg = _load(tmp_path, f"{key}: {value}\n")
    assert getattr(reg, attr) == default
    assert f"{key} must be a positive integer" in out.text()


def test_br008_registry_valid_numbers_are_kept(tmp_path):
    reg = _load(tmp_path, "backlog_threshold: 3\nstale_days: 10\n")
    assert (reg.backlog_threshold, reg.stale_days) == (3, 10)


@pytest.mark.parametrize("value", ["[org/repo]", "org/repo", "5"])
def test_br007_registry_repos_not_a_map_gives_no_repo(tmp_path, out, value):
    reg = _load(tmp_path, f"repos: {value}\n")
    assert reg.repos == {}
    assert "repos must be a map" in out.text()


def test_br007_registry_key_not_owner_name_is_skipped(tmp_path, out):
    reg = _load(tmp_path, "repos:\n  justname: {}\n  a/b/c: {}\n"
                          "  org/api: {}\n")
    assert reg.repos == {"org/api": ""}
    log = out.text()
    assert "'justname' is not owner/name" in log
    assert "'a/b/c' is not owner/name" in log


def test_br009_registry_repo_without_base_stays_with_empty_base(tmp_path):
    reg = _load(tmp_path, "repos:\n  org/api:\n  org/web: {}\n"
                          "  org/lib: {base: main}\n")
    assert reg.repos == {"org/api": "", "org/web": "", "org/lib": "main"}


@pytest.mark.parametrize("conf", ["5", "[main]", "{base: 7}", "{base: ''}"])
def test_br009_registry_repo_with_bad_settings_has_no_base(tmp_path, conf):
    reg = _load(tmp_path, f"repos:\n  org/api: {conf}\n")
    assert reg.repos == {"org/api": ""}


def test_br009_registry_long_lived_adds_the_bases(tmp_path):
    reg = _load(tmp_path, "repos:\n  org/api: {base: release}\n"
                          "  org/web:\n")
    long_lived = reg.long_lived()
    assert {"main", "master", "develop", "development", "release"} <= long_lived
    assert "" not in long_lived
