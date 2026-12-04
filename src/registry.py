"""Registry (config/repos.yml): the repos the scheduled routines walk and the
settings of those routines (PRD section 6). Layout: config/repos.example.yml.

Every key is optional. A value of the wrong type falls back to its default
with a log, so a typo never stops a routine.
"""

from dataclasses import dataclass, field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml

DEFAULT_TIMEZONE = "America/Sao_Paulo"
DEFAULT_BACKLOG_THRESHOLD = 25
DEFAULT_STALE_DAYS = 7

# Long-lived branches besides the bases of the registry (CONTEXT.md).
_LONG_LIVED = {"main", "master", "develop", "development"}


@dataclass(frozen=True)
class Registry:
    timezone: ZoneInfo = field(default_factory=lambda: ZoneInfo(DEFAULT_TIMEZONE))
    backlog_threshold: int = DEFAULT_BACKLOG_THRESHOLD
    stale_days: int = DEFAULT_STALE_DAYS
    # owner/name -> base branch; "" when the repo declares no base.
    repos: dict[str, str] = field(default_factory=dict)

    def long_lived(self) -> set[str]:
        """A PR from one of these only moves work already counted (BR-009)."""
        return _LONG_LIVED | {base for base in self.repos.values() if base}


def _positive_int(data: dict, key: str, default: int) -> int:
    value = data.get(key, default)
    # bool is an int in Python; `true` is not a valid count.
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    print(f"Registry: {key} must be a positive integer; using {default}.")
    return default


def _timezone(data: dict) -> ZoneInfo:
    name = data.get("timezone", DEFAULT_TIMEZONE)
    if isinstance(name, str) and name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    print(f"Registry: timezone {name!r} is not valid; using {DEFAULT_TIMEZONE}.")
    return ZoneInfo(DEFAULT_TIMEZONE)


def _repos(data: dict) -> dict[str, str]:
    raw = data.get("repos") or {}
    if not isinstance(raw, dict):
        print("Registry: repos must be a map of owner/name to settings; "
              "no repo read.")
        return {}
    repos: dict[str, str] = {}
    for name, conf in raw.items():
        if not isinstance(name, str) or name.count("/") != 1:
            print(f"Registry: {name!r} is not owner/name; skipped.")
            continue
        base = conf.get("base") if isinstance(conf, dict) else None
        if conf is not None and not isinstance(conf, dict):
            print(f"Registry: settings of {name} are not a map; no base.")
        if base is not None and not (isinstance(base, str) and base):
            print(f"Registry: base of {name} is not a branch name; no base.")
            base = None
        # A repo without base stays: the digest and the daily routine use it;
        # the metrics skip it (BR-009).
        repos[name] = base or ""
    return repos


def load(path: str, current_repo: str) -> Registry:
    """Read the registry once. A missing file means a single-repo org (PRD
    section 5): the routines read only the repo running them, with no base."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = yaml.safe_load(fh) or {}
    except FileNotFoundError:
        if not current_repo:
            print(f"Registry not found at {path} and GITHUB_REPOSITORY is not "
                  "set; no repo to read.")
            return Registry()
        print(f"Registry not found at {path}; using {current_repo} only.")
        return Registry(repos={current_repo: ""})
    if not isinstance(data, dict):
        print(f"Registry at {path} is not a map; using the defaults, no repo.")
        data = {}
    return Registry(
        timezone=_timezone(data),
        backlog_threshold=_positive_int(data, "backlog_threshold",
                                        DEFAULT_BACKLOG_THRESHOLD),
        stale_days=_positive_int(data, "stale_days", DEFAULT_STALE_DAYS),
        repos=_repos(data),
    )
