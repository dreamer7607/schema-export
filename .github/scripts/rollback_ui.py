#!/usr/bin/env python3
"""GPT-free, owner-comment approval wrapper for the existing Service Bridge rollback engine."""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from load_undo_redo_config import load as load_config
SERVICE_CONFIG = load_config()
REPO = os.environ.get("GITHUB_REPOSITORY", "local/test")
OWNER = REPO.split("/", 1)[0]
BEGIN = "<!-- SERVICE_BRIDGE_STATE_BEGIN -->"
END = "<!-- SERVICE_BRIDGE_STATE_END -->"
API = "https://api.github.com"


def fail(message: str) -> None:
    raise SystemExit("ERROR: " + message)


def api_request(method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        fail("GITHUB_TOKEN is missing")
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        API + path,
        data=data,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "shared-rollback-ui/1.0",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        fail("GitHub API request failed (" + str(exc.code) + "): " + detail[:1000])
    except Exception as exc:
        fail("GitHub API transport failed: " + type(exc).__name__)
    try:
        return json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        fail("GitHub API returned invalid JSON")


def parse_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in body.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            if key in fields:
                fail("Duplicate Issue field: " + key)
            fields[key] = value.strip()
    return fields


def state_fields(body: str) -> dict[str, str]:
    if body.count(BEGIN) != 1 or body.count(END) != 1:
        fail("Service Bridge state block missing or duplicated")
    raw = body.split(BEGIN, 1)[1].split(END, 1)[0]
    return parse_fields(raw)


def issue_path(issue_number: int) -> str:
    return f"/repos/{REPO}/issues/{issue_number}"


def fetch_issue(issue_number: int) -> dict[str, Any]:
    issue = api_request("GET", issue_path(issue_number))
    if issue.get("user", {}).get("login") != OWNER:
        fail("Rollback Issue owner mismatch")
    if not str(issue.get("title", "")).startswith("[ROLLBACK PLAN]"):
        fail("Rollback Issue title mismatch")
    return issue


def approval_body(body: str, batch_number: int, state: dict[str, str]) -> str:
    prefix = f"SERVICE_BRIDGE_BATCH_{batch_number}_"
    plan_hash = state.get(prefix + "PLAN_HASH", "")
    if not re.fullmatch(r"[0-9a-f]{64}", plan_hash):
        fail("Batch " + str(batch_number) + " has no valid PREVIEW plan hash")
    folder_id = state.get("SERVICE_BRIDGE_FOLDER_ID", "")
    if not folder_id:
        fail("PREVIEW state has no Drive folder ID")
    cleaned = [
        line for line in body.splitlines()
        if not line.startswith("SERVICE_BRIDGE_APPROVE_BATCH=")
        and not line.startswith("SERVICE_BRIDGE_APPROVED_PLAN_HASH=")
        and not line.startswith("SERVICE_BRIDGE_CONFIRM=")
        and not line.startswith("SERVICE_BRIDGE_APPROVAL_SOURCE=")
    ]
    cleaned.extend([
        "SERVICE_BRIDGE_APPROVE_BATCH=" + str(batch_number),
        "SERVICE_BRIDGE_APPROVED_PLAN_HASH=" + plan_hash,
        "SERVICE_BRIDGE_CONFIRM=APPLY " + folder_id + " " + plan_hash[:12],
        "SERVICE_BRIDGE_APPROVAL_SOURCE=MANUAL_COMMENT",
    ])
    return "\n".join(cleaned).rstrip() + "\n"


def synthetic_edit_event(issue: dict[str, Any], previous_body: str) -> str:
    event = {
        "action": "edited",
        "repository": {"full_name": REPO},
        "sender": {"login": OWNER},
        "issue": issue,
        "changes": {"body": {"from": previous_body}},
    }
    path = pathlib.Path("rollback_ui_apply_event.json")
    path.write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
    return str(path.resolve())


def wait_for_batch(issue_number: int, batch_number: int, timeout_seconds: int = 600) -> dict[str, str]:
    prefix = f"SERVICE_BRIDGE_BATCH_{batch_number}_"
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        issue = fetch_issue(issue_number)
        state = state_fields(issue.get("body") or "")
        status = state.get(prefix + "STATUS", "")
        if status == "APPLY_VERIFIED":
            return state
        if status == "FAILED" or state.get("SERVICE_BRIDGE_STATUS") == "FAILED":
            fail("Batch " + str(batch_number) + " callback reports FAILED. Stop and inspect the Issue.")
        time.sleep(5)
    fail("Timed out waiting for APPLY callback for batch " + str(batch_number))


def bind_previous_target() -> None:
    if os.environ.get("GITHUB_REPOSITORY") != REPO:
        fail("Wrong repository")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    try:
        event = json.loads(pathlib.Path(event_path).read_text(encoding="utf-8"))
        plan = json.loads(pathlib.Path("rollback_plan.json").read_text(encoding="utf-8"))
    except Exception:
        fail("Issue event or rollback planner artifact is missing")
    issue_event = event.get("issue") or {}
    if event.get("action") != "opened" or issue_event.get("user", {}).get("login") != OWNER:
        fail("Target binding requires an owner-created rollback Issue")
    issue_number = int(issue_event["number"])
    issue = fetch_issue(issue_number)
    body = issue.get("body") or ""
    fields = parse_fields(body)
    if fields.get("ROLLBACK_UI_SOURCE") != "PREVIOUS_DRIVE_VERSION" or fields.get("TARGET_COMMIT", "").lower() != "previous":
        fail("Issue is not the Previous Drive Version template")
    target = str(plan.get("target_commit", "")).lower()
    if not re.fullmatch(r"[0-9a-f]{40}", target):
        fail("Planner did not resolve a valid target Commit SHA")
    pattern = re.compile(r"(?m)^TARGET_COMMIT=PREVIOUS\s*$", re.I)
    if len(pattern.findall(body)) != 1:
        fail("Issue must contain exactly one TARGET_COMMIT=PREVIOUS field")
    updated_body = pattern.sub("TARGET_COMMIT=" + target, body)
    api_request("PATCH", issue_path(issue_number), {"body": updated_body})
    print("ROLLBACK_ISSUE=" + str(issue_number))
    print("RESOLVED_TARGET_COMMIT=" + target)
    print("TARGET_SELECTION=PREVIOUS_DRIVE_SYNC_SNAPSHOT")
    print("NO_DRIVE_MUTATION=true")


def approve_from_comment() -> None:
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        fail("Rollback approval UI may run only on the configured repository main branch")
    if not os.environ.get("GH_APP_TOKEN"):
        fail("GH_APP_TOKEN is missing")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    try:
        event = json.loads(pathlib.Path(event_path).read_text(encoding="utf-8"))
    except Exception:
        fail("Issue comment event is missing or invalid")
    comment = event.get("comment") or {}
    issue_event = event.get("issue") or {}
    if (
        event.get("action") != "created"
        or event.get("sender", {}).get("login") != OWNER
        or comment.get("user", {}).get("login") != OWNER
        or comment.get("body", "").strip() != "/approve"
        or issue_event.get("user", {}).get("login") != OWNER
        or not str(issue_event.get("title", "")).startswith("[ROLLBACK PLAN]")
    ):
        fail("Only the repository owner comment '/approve' on a rollback Issue is accepted")

    issue_number = int(issue_event["number"])
    issue = fetch_issue(issue_number)
    body = issue.get("body") or ""
    fields = parse_fields(body)
    is_previous = fields.get("ROLLBACK_UI_SOURCE") == "PREVIOUS_DRIVE_VERSION"
    is_undo_redo = fields.get("UNDO_REDO_ACTION", "").upper() in {"UNDO", "REDO"}
    if not (is_previous or is_undo_redo):
        fail("Issue is not a supported Previous, Undo or Redo rollback request")
    state = state_fields(body)
    if state.get("SERVICE_BRIDGE_STATUS") != "PREVIEW_READY":
        fail("Rollback PREVIEW is not ready for APPLY")
    if state.get("SERVICE_BRIDGE_TARGET_COMMIT") != fields.get("TARGET_COMMIT"):
        fail("Resolved target commit does not match the Service Bridge PREVIEW state")
    if state.get("SERVICE_BRIDGE_FOLDER_ID") != SERVICE_CONFIG["drive_folder_id"]:
        fail("Unexpected Drive folder in PREVIEW state")
    if fields.get("SERVICE_BRIDGE_APPROVE_BATCH"):
        print("ROLLBACK_APPLY_ALREADY_REQUESTED=true")
        print("AWAIT_SERVICE_BRIDGE_CALLBACK=true")
        return

    batch_numbers = sorted({
        int(match.group(1))
        for key in state
        if (match := re.fullmatch(r"SERVICE_BRIDGE_BATCH_(\d+)_STATUS", key))
        and state[key] == "PREVIEW_READY"
    })
    if not batch_numbers:
        fail("No PREVIEW_READY batches are available")

    print("ROLLBACK_ISSUE=" + str(issue_number))
    print("TARGET_COMMIT=" + state["SERVICE_BRIDGE_TARGET_COMMIT"])
    print("BATCHES=" + ",".join(map(str, batch_numbers)))
    print("APPROVAL_SOURCE=OWNER_COMMENT")
    # The callback uses this workflow's transaction lock. Dispatch one batch,
    # then release the lock so verification can run. Advancing approval fields
    # here would also invalidate the central worker's live-Issue validation.
    for batch_number in batch_numbers[:1]:
        issue = fetch_issue(issue_number)
        previous_body = issue.get("body") or ""
        current_state = state_fields(previous_body)
        prefix = f"SERVICE_BRIDGE_BATCH_{batch_number}_"
        if current_state.get(prefix + "STATUS") == "APPLY_VERIFIED":
            continue
        if current_state.get(prefix + "STATUS") != "PREVIEW_READY":
            fail("Batch " + str(batch_number) + " is no longer PREVIEW_READY")
        updated_body = approval_body(previous_body, batch_number, current_state)
        updated_issue = api_request("PATCH", issue_path(issue_number), {"body": updated_body})
        synthetic_path = synthetic_edit_event(updated_issue, previous_body)
        env = os.environ.copy()
        env["GITHUB_EVENT_PATH"] = synthetic_path
        env["GITHUB_REPOSITORY"] = REPO
        env["GITHUB_REF"] = "refs/heads/main"
        result = subprocess.run(
            [sys.executable, ".github/scripts/service_bridge_dispatch.py", "apply"],
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        print(result.stdout[-6000:])
        if result.returncode != 0:
            fail("Service Bridge APPLY dispatch failed for batch " + str(batch_number))
        print("BATCH_" + str(batch_number) + "_STATUS=APPLY_REQUESTED")

    api_request(
        "POST",
        issue_path(issue_number) + "/comments",
        {"body": "## Rollback Drive APPLY requested\nThe next reviewed batch was dispatched. This workflow releases the transaction lock so the callback can verify live Drive. Wait for its result. If batches remain PREVIEW_READY, comment `/approve` again after the callback; each approval dispatches one batch. Continue with Drive Sync PREVIEW and separate Push approval only after SERVICE_BRIDGE_STATUS=APPLY_COMPLETE. No Git Push, Cloud Build, or Deploy was started."},
    )
    print("ROLLBACK_APPLY_REQUESTED=true")
    print("AWAIT_SERVICE_BRIDGE_STATUS=APPLY_COMPLETE")
    print("GIT_PUSH=false")
    print("BUILD_DEPLOY=false")


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or sys.argv[1] not in {"bind-target", "apply-comment"}:
            fail("Usage: rollback_ui.py bind-target|apply-comment")
        if sys.argv[1] == "bind-target":
            bind_previous_target()
        else:
            approve_from_comment()
    except SystemExit:
        raise
    except Exception as exc:
        print("ERROR: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        raise SystemExit(1)
