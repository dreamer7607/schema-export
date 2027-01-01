"""Download the exact immutable planner artifact without a Node extraction dependency."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request
import zipfile


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def normalize_digest(digest):
    if re.fullmatch(r"[0-9a-f]{64}", digest):
        digest = "sha256:" + digest
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise ValueError("Invalid expected artifact digest")
    return digest


def verified_entries(raw, digest):
    digest = normalize_digest(digest)
    if "sha256:" + hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Artifact ZIP SHA256 mismatch")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        names = archive.namelist()
        if len(names) != 2 or set(names) != {"rollback_plan.json", "rollback_summary.md"}:
            raise ValueError("Unexpected or duplicate planner artifact entries")
        return {name: archive.read(name) for name in names}


def main():
    repo = os.environ["GITHUB_REPOSITORY"]
    artifact_id = os.environ["ARTIFACT_ID"]
    expected = normalize_digest(os.environ["ARTIFACT_DIGEST"])
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not artifact_id.isdigit():
        raise ValueError("Invalid artifact repository or ID")
    url = "https://api.github.com/repos/" + repo + "/actions/artifacts/" + artifact_id
    headers = {"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as response:
        meta = json.load(response)
    if (str(meta.get("id")) != artifact_id or meta.get("expired") is not False
            or meta.get("digest") != expected
            or meta.get("name") != os.environ["EXPECTED_ARTIFACT_NAME"]
            or str(meta.get("workflow_run", {}).get("id")) != os.environ["EXPECTED_ARTIFACT_RUN_ID"]):
        raise ValueError("Planner artifact metadata identity mismatch")
    request = urllib.request.Request(url + "/zip", headers=headers)
    try:
        response = urllib.request.build_opener(NoRedirect).open(request, timeout=60)
    except urllib.error.HTTPError as exc:
        if exc.code != 302:
            raise
        location = exc.headers["Location"]
        if not location.startswith("https://"):
            raise ValueError("Artifact redirect must use HTTPS")
        # The temporary blob URL must never receive the GitHub API token.
        response = urllib.request.urlopen(location, timeout=120)
    with response:
        raw = response.read()
    entries = verified_entries(raw, expected)
    destination = Path(os.environ["ARTIFACT_DESTINATION"])
    if destination.is_absolute() or ".." in destination.parts or destination.is_symlink():
        raise ValueError("Unsafe artifact destination")
    destination.mkdir(parents=True, exist_ok=True)
    for name, data in entries.items():
        target = destination / name
        if target.exists() or target.is_symlink():
            raise ValueError("Artifact destination already contains an entry")
        target.write_bytes(data)
    print("PLANNER_ARTIFACT_SHA256=VERIFIED")


if __name__ == "__main__":
    main()
