"""Check GitHub for a newer ModShot release.

Off until GITHUB_REPO is filled in ("owner/name"). It only ever tells the user;
nothing is downloaded or installed automatically.
"""
from __future__ import annotations

import json
import re
import urllib.request

from .. import VERSION

GITHUB_REPO = "poplarponderosa-code/ModShot"   # update checks use this repo's latest release
CHECK_EVERY = 24 * 3600   # at most once a day


def enabled() -> bool:
    return bool(GITHUB_REPO.strip())


def parse_version(text: str) -> tuple[int, ...]:
    """'v1.10.2' -> (1, 10, 2). Anything after the numbers (e.g. '-beta') is ignored."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", text or "")
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def is_newer(latest: str, current: str = VERSION) -> bool:
    a, b = parse_version(latest), parse_version(current)
    width = max(len(a), len(b))
    return bool(a) and a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def latest_release(repo: str = "", timeout: float = 6.0) -> tuple[str, str] | None:
    """(version, download page URL) of the newest GitHub release, or None."""
    repo = (repo or GITHUB_REPO).strip()
    if not repo:
        return None
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest",
                                 headers={"Accept": "application/vnd.github+json",
                                          "User-Agent": f"ModShot/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:   # noqa: S310 - fixed https URL
        data = json.loads(resp.read().decode("utf-8"))
    tag = data.get("tag_name") or ""
    url = data.get("html_url") or f"https://github.com/{repo}/releases/latest"
    return (tag.lstrip("v"), url) if tag else None


def check(force: bool = False, last_check: float = 0.0, now: float = 0.0) -> dict:
    """Run a check if it's due. Returns {"checked", "newer", "version", "url", "error"}."""
    import time
    now = now or time.time()
    out = {"checked": False, "newer": False, "version": "", "url": "", "error": ""}
    if not enabled() or (not force and now - last_check < CHECK_EVERY):
        return out
    out["checked"] = True
    try:
        found = latest_release()
    except Exception as exc:   # offline, rate-limited, etc.: never bother the user on startup
        out["error"] = str(exc)
        return out
    if found and is_newer(found[0]):
        out.update(newer=True, version=found[0], url=found[1])
    return out
