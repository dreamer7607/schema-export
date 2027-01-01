#!/usr/bin/env python3
"""Service-neutral GitHub Issue-backed Undo/Redo state manager."""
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
import undo_redo_core as core
from load_undo_redo_config import load as load_config

CONFIG = load_config()
REPO = os.environ.get("GITHUB_REPOSITORY", "")
if "/" not in REPO:
    REPO = "local/test"
OWNER = REPO.split("/", 1)[0]
STATE_TITLE = CONFIG["state_issue_title"]
STATE_BEGIN = "<!-- UNDO_REDO_STATE_BEGIN -->"
STATE_END = "<!-- UNDO_REDO_STATE_END -->"
AUDIT_MARKER = "<!-- UNDO_REDO_AUDIT -->"
API = "https://api.github.com"
MANIFEST = CONFIG["manifest_path"]


def fail(message: str) -> None:
    raise SystemExit("ERROR: " + message)


def api_request(method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        fail("GITHUB_TOKEN is missing.")
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        API + path,
        data=data,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "shared-undo-redo-engine/1.0",
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=45) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        fail("GitHub API request failed (" + str(exc.code) + "): " + detail[:1000])
    except Exception as exc:
        fail("GitHub API transport failed: " + type(exc).__name__)
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        fail("GitHub API returned invalid JSON.")


def repo_check() -> None:
    if not REPO or os.environ.get("GITHUB_REPOSITORY") != REPO:
        fail("Wrong GitHub repository.")


def parse_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in body.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            if key in fields:
                fail("Duplicate control field: " + key)
            fields[key] = value.strip()
    return fields


def set_fields(body: str, updates: dict[str, str]) -> str:
    lines = body.splitlines()
    for key, value in updates.items():
        pattern = re.compile(r"^" + re.escape(key) + r"=")
        matches = [i for i, line in enumerate(lines) if pattern.match(line)]
        if len(matches) > 1:
            fail("Duplicate control field: " + key)
        line = key + "=" + value
        if matches:
            lines[matches[0]] = line
        else:
            lines.append(line)
    return "\n".join(lines).rstrip() + "\n"


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        fail("Git command failed: git " + " ".join(args) + "\n" + result.stderr.strip())
    return result.stdout.strip()


def manifest_records(commit: str) -> tuple[dict[str, dict[str, Any]], str]:
    try:
        raw = subprocess.check_output(["git", "show", commit + ":" + MANIFEST], stderr=subprocess.PIPE)
        blob = git("rev-parse", commit + ":" + MANIFEST)
        manifest = json.loads(raw.decode("utf-8"))
    except Exception:
        fail("Could not read the V2 Drive Sync manifest at " + commit[:12] + ".")
    if manifest.get("schema_version") != 2 or not isinstance(manifest.get("files"), dict):
        fail("Unsupported or invalid V2 Drive Sync manifest.")
    records = {}
    for path, item in manifest["files"].items():
        if not isinstance(item, dict):
            fail("Invalid manifest record: " + str(path))
        records[path] = {
            "sha256": item.get("sha256"),
            "size": item.get("size"),
            "mime_type": item.get("mime_type") or "application/octet-stream",
        }
    return records, blob


def state_body(state: dict[str, Any]) -> str:
    return (
        "# Undo/Redo state for this repository\n\n"
        "Managed by GitHub Actions. Do not edit the JSON block manually. "
        "GitHub Commit SHA remains the permanent source of file versions.\n\n"
        + STATE_BEGIN + "\n"
        + json.dumps(state, ensure_ascii=False, sort_keys=True, indent=2)
        + "\n" + STATE_END + "\n"
    )


def extract_state(body: str) -> dict[str, Any]:
    if body.count(STATE_BEGIN) != 1 or body.count(STATE_END) != 1:
        fail("Undo/Redo state markers are missing or duplicated.")
    raw = body.split(STATE_BEGIN, 1)[1].split(STATE_END, 1)[0].strip()
    try:
        state = json.loads(raw)
    except Exception:
        fail("Undo/Redo state JSON is invalid.")
    try:
        core.validate_state(state, REPO)
    except Exception as exc:
        fail(str(exc))
    return state


def find_state_issue(create: bool = False, initial_state: dict[str, Any] | None = None) -> dict[str, Any] | None:
    matches = []
    page = 1
    while page <= 10:
        items = api_request("GET", f"/repos/{REPO}/issues?state=all&per_page=100&page={page}")
        if not items:
            break
        matches.extend(x for x in items if not x.get("pull_request") and x.get("title") == STATE_TITLE)
        if len(items) < 100:
            break
        page += 1
    if len(matches) > 1:
        fail("Multiple Undo/Redo state Issues exist; manual reconciliation is required.")
    if matches:
        if matches[0].get("state") != "open":
            fail("The Undo/Redo state Issue is closed; do not create a replacement automatically.")
        return matches[0]
    if not create:
        return None
    if initial_state is None:
        fail("Initial state is required to create the state Issue.")
    return api_request("POST", f"/repos/{REPO}/issues", {
        "title": STATE_TITLE,
        "body": state_body(initial_state),
    })


def save_state(issue: dict[str, Any], state: dict[str, Any]) -> None:
    core.validate_state(state, REPO)
    api_request("PATCH", f"/repos/{REPO}/issues/{issue['number']}", {"body": state_body(state)})


def audit(issue_number: int, action: str, details: dict[str, Any]) -> None:
    body = AUDIT_MARKER + "\n" + "## Undo/Redo " + action + "\n\n"
    body += "\n".join("- " + str(k) + ": " + str(v) for k, v in details.items())
    api_request("POST", f"/repos/{REPO}/issues/{issue_number}/comments", {"body": body})


def load_state_issue() -> tuple[dict[str, Any], dict[str, Any]]:
    issue = find_state_issue(create=False)
    if issue is None:
        fail("Undo/Redo history has not been initialized. Complete the baseline Drive Sync Push first.")
    return issue, extract_state(issue.get("body") or "")


def event_payload() -> dict[str, Any]:
    path = os.environ.get("GITHUB_EVENT_PATH", "")
    try:
        return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except Exception:
        fail("GitHub event payload is missing or invalid.")


def prepare() -> None:
    repo_check()
    event = event_payload()
    issue = event.get("issue") or {}
    if event.get("action") != "opened" or issue.get("user", {}).get("login") != OWNER:
        fail("Undo/Redo target resolution requires a new owner-created Issue.")
    if not str(issue.get("title", "")).startswith("[ROLLBACK PLAN]"):
        fail("Undo/Redo Issue title is invalid.")
    body = issue.get("body") or ""
    fields = parse_fields(body)
    action = fields.get("UNDO_REDO_ACTION", "").upper()
    if action not in {"UNDO", "REDO"} or fields.get("TARGET_COMMIT") != "UNDO_REDO":
        fail("Issue does not contain a valid Undo/Redo action.")
    state_issue, state = load_state_issue()
    if state.get("pending"):
        fail("Another Undo/Redo operation is pending. Complete its Drive Sync Push or resolve it before starting another.")
    state = core.prune_state(state)
    save_state(state_issue, state)
    git("fetch", "origin", "main")
    head = git("rev-parse", "HEAD")
    if git("rev-parse", "origin/main") != head:
        fail("Checkout is not the current origin/main SHA.")
    records, _ = manifest_records(head)
    current_fp = core.fingerprint_records(records)
    current = state["states"][state["cursor"]]
    if current["fingerprint"] != current_fp:
        fail("Git main file state differs from the recorded Undo/Redo cursor.")
    try:
        target_index, target = core.target_for(state, action, current_fp)
    except Exception as exc:
        fail(str(exc))
    target_commit = target.get("latest_commit_sha") or target["commit_sha"]
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", target_commit, head], check=False)
    if ancestor.returncode != 0:
        fail("Undo/Redo target Commit is not an ancestor of current main.")
    operation_id = __import__("uuid").uuid4().hex
    updates = {
        "TARGET_COMMIT": target_commit,
        "EXPECTED_HEAD": head,
        "UNDO_REDO_OPERATION_ID": operation_id,
        "UNDO_REDO_SOURCE_FINGERPRINT": current_fp,
        "UNDO_REDO_TARGET_FINGERPRINT": target["fingerprint"],
        "UNDO_REDO_STATE_ISSUE_NUMBER": str(state_issue["number"]),
    }
    updated_body = set_fields(body, updates)
    api_request("PATCH", f"/repos/{REPO}/issues/{issue['number']}", {"body": updated_body})
    event["issue"]["body"] = updated_body
    pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
    set_output("action", action)
    set_output("target_commit", target_commit)
    set_output("expected_head", head)
    set_output("operation_id", operation_id)
    set_output("source_fingerprint", current_fp)
    set_output("target_fingerprint", target["fingerprint"])
    set_output("state_issue_number", str(state_issue["number"]))
    print("UNDO_REDO_ACTION=" + action)
    print("UNDO_REDO_OPERATION_ID=" + operation_id)
    print("UNDO_REDO_TARGET_COMMIT=" + target_commit)
    print("UNDO_REDO_TARGET_INDEX=" + str(target_index))
    print("UNDO_REDO_STATE_ISSUE=" + str(state_issue["number"]))
    print("NO_DRIVE_MUTATION=true")


def reserve_callback() -> None:
    repo_check()
    event = event_payload()
    payload = event.get("client_payload") or {}
    if event.get("action") != "mdm.rollback.preview" or payload.get("mode") != "PREVIEW":
        fail("Undo/Redo reservation requires a successful MDM PREVIEW callback.")
    source = payload.get("source") or {}
    issue_number = source.get("issue_number")
    if not isinstance(issue_number, int) or issue_number <= 0:
        fail("Callback source Issue number is invalid.")
    issue = api_request("GET", f"/repos/{REPO}/issues/{issue_number}")
    if issue.get("user", {}).get("login") != OWNER:
        fail("Callback source Issue owner mismatch.")
    fields = parse_fields(issue.get("body") or "")
    action = fields.get("UNDO_REDO_ACTION", "").upper()
    if action not in {"UNDO", "REDO"}:
        print("UNDO_REDO_RESERVATION=NOT_REQUIRED")
        return
    operation_id = fields.get("UNDO_REDO_OPERATION_ID", "")
    if not re.fullmatch(r"[0-9a-f]{32}", operation_id):
        fail("Undo/Redo operation identity is missing.")
    try:
        plan = json.loads(pathlib.Path("bridge-artifact/rollback_plan.json").read_text(encoding="utf-8"))
    except Exception:
        fail("Immutable rollback plan artifact is missing.")
    meta = plan.get("undo_redo") or {}
    if meta.get("action") != action or meta.get("operation_id") != operation_id:
        fail("Rollback plan Undo/Redo identity mismatch.")
    if plan.get("current_drive_snapshot", {}).get("content_fingerprint") != fields.get("UNDO_REDO_SOURCE_FINGERPRINT"):
        fail("Live Drive does not match the recorded current Undo/Redo state.")
    if plan.get("target_state_fingerprint") != fields.get("UNDO_REDO_TARGET_FINGERPRINT"):
        fail("Target Commit file state does not match the selected Undo/Redo state.")
    if plan.get("target_commit") != fields.get("TARGET_COMMIT") or plan.get("current_head") != fields.get("EXPECTED_HEAD"):
        fail("Rollback plan Commit identity mismatch.")
    state_issue, state = load_state_issue()
    if str(state_issue["number"]) != fields.get("UNDO_REDO_STATE_ISSUE_NUMBER"):
        fail("Undo/Redo state Issue identity mismatch.")
    try:
        core.begin_move(
            state, action, operation_id, int(issue_number), fields["TARGET_COMMIT"],
            fields["UNDO_REDO_SOURCE_FINGERPRINT"], fields["UNDO_REDO_TARGET_FINGERPRINT"]
        )
    except Exception as exc:
        fail(str(exc))
    save_state(state_issue, state)
    audit(state_issue["number"], "PREVIEW_RESERVED", {
        "action": action, "operation_id": operation_id, "request_issue": issue_number,
        "target_commit": fields["TARGET_COMMIT"], "source_fingerprint": fields["UNDO_REDO_SOURCE_FINGERPRINT"],
        "target_fingerprint": fields["UNDO_REDO_TARGET_FINGERPRINT"],
    })
    print("UNDO_REDO_RESERVED=true")
    print("UNDO_REDO_STATE_ISSUE=" + str(state_issue["number"]))


def pre_sync(candidate_fingerprint: str) -> None:
    repo_check()
    if not re.fullmatch(r"[0-9a-f]{64}", candidate_fingerprint):
        fail("Candidate file-state fingerprint is invalid.")
    state_issue = find_state_issue(create=False)
    if state_issue is None:
        print("UNDO_REDO_STATE=NOT_INITIALIZED")
        return
    state = extract_state(state_issue.get("body") or "")
    head = git("rev-parse", "HEAD")
    records, _ = manifest_records(head)
    main_fp = core.fingerprint_records(records)
    if main_fp != state["states"][state["cursor"]]["fingerprint"]:
        fail("Git main differs from the recorded Undo/Redo cursor; Push is blocked.")
    pending = state.get("pending")
    if pending:
        if candidate_fingerprint != pending["target_fingerprint"]:
            fail("Drive Sync candidate does not match the pending Undo/Redo target; Push is blocked.")
        if pending["source_fingerprint"] != main_fp:
            fail("Pending Undo/Redo source no longer matches Git main; Push is blocked.")
        print("UNDO_REDO_PENDING_TARGET_MATCH=true")
    else:
        print("UNDO_REDO_STATE=READY")


def record_sync() -> None:
    repo_check()
    pushed_commit = os.environ.get("PUSHED_COMMIT", "").strip()
    if not pushed_commit:
        print("UNDO_REDO_RECORD=NO_PUSH")
        return
    if not re.fullmatch(r"[0-9a-f]{40}", pushed_commit):
        fail("PUSHED_COMMIT is invalid.")
    records, manifest_blob = manifest_records(pushed_commit)
    fp = core.fingerprint_records(records)
    issue = find_state_issue(create=False)
    if issue is None:
        state = core.new_state(REPO, "main", pushed_commit, records, manifest_blob)
        issue = find_state_issue(create=True, initial_state=state)
        action = "BASELINE"
    else:
        state = extract_state(issue.get("body") or "")
        latest = state.get("states", [])[state["cursor"]].get("latest_commit_sha")
        if latest == pushed_commit and not state.get("pending"):
            print("UNDO_REDO_RECORD=ALREADY_RECORDED")
            return
        try:
            state = core.record_normal_push(state, REPO, "main", pushed_commit, records, manifest_blob)
        except Exception as exc:
            fail(str(exc))
        action = state["audit"][-1]["action"]
        save_state(issue, state)
    audit(issue["number"], action, {
        "commit_sha": pushed_commit, "fingerprint": fp, "file_count": len(records),
        "cursor": state["cursor"], "state_count": len(state["states"]),
    })
    print("UNDO_REDO_RECORD=" + action)
    print("UNDO_REDO_STATE_ISSUE=" + str(issue["number"]))
    print("UNDO_REDO_CURSOR=" + str(state["cursor"]))
    print("UNDO_REDO_STATE_COUNT=" + str(len(state["states"])))


def set_output(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(key + "=" + value.replace("\n", " ") + "\n")


def reconcile_failed() -> None:
    repo_check()
    event = event_payload()
    if event.get("action") != "mdm.rollback.failed":
        fail("Failure reconciliation requires an MDM failure callback.")
    payload = event.get("client_payload") or {}
    if payload.get("source_repository") != CONFIG["mdm_repository"]:
        fail("Failure callback source repository mismatch.")
    if (payload.get("plan") or {}).get("folder_id") != CONFIG["drive_folder_id"]:
        fail("Failure callback Drive folder mismatch.")
    if payload.get("mode") != "APPLY":
        fail("Failure reconciliation is only for APPLY callbacks.")
    source = payload.get("source") or {}
    issue_number = source.get("issue_number")
    if not isinstance(issue_number, int) or issue_number <= 0:
        fail("Callback source Issue number is invalid.")
    source_issue = api_request("GET", f"/repos/{REPO}/issues/{issue_number}")
    if source_issue.get("user", {}).get("login") != OWNER or not str(source_issue.get("title", "")).startswith("[ROLLBACK PLAN]"):
        fail("Callback source Issue identity mismatch.")
    fields = parse_fields(source_issue.get("body") or "")
    action = fields.get("UNDO_REDO_ACTION", "").upper()
    if action not in {"UNDO", "REDO"}:
        set_output("outcome", "NOT_UNDO_REDO")
        print("UNDO_REDO_RECONCILIATION=NOT_UNDO_REDO")
        return
    state_issue, state = load_state_issue()
    pending = state.get("pending")
    operation_id = fields.get("UNDO_REDO_OPERATION_ID", "")
    if not pending:
        target_fingerprint = fields.get("UNDO_REDO_TARGET_FINGERPRINT", "")
        completed = any(
            item.get("operation_id") == operation_id
            and item.get("issue_number") == issue_number
            and item.get("action") == action
            and item.get("fingerprint") == target_fingerprint
            for item in state.get("audit", [])
        )
        current_fingerprint = state["states"][state["cursor"]]["fingerprint"]
        if completed and current_fingerprint == target_fingerprint:
            set_output("outcome", "TARGET_ALREADY_PUSHED")
            print("UNDO_REDO_RECONCILIATION=TARGET_ALREADY_PUSHED")
            return
        set_output("outcome", "NO_PENDING")
        print("UNDO_REDO_RECONCILIATION=NO_PENDING")
        return
    if (
        pending.get("issue_number") != issue_number
        or pending.get("operation_id") != operation_id
        or pending.get("action") != action
        or pending.get("target_commit") != (payload.get("plan") or {}).get("target_commit")
    ):
        fail("Failure callback does not match the active pending Undo/Redo operation.")
    result = payload.get("result") or {}
    error = str(result.get("error", ""))
    execution_started_at = result.get("execution_started_at")
    ambiguous_transport = "Apps Script transport failed" in error or "TimeoutError" in error or "timed out" in error.lower()
    if ambiguous_transport:
        if not isinstance(execution_started_at, (int, float)) or execution_started_at <= 0:
            pending["reconciliation"] = "AMBIGUOUS_WITHOUT_START_TIME"
            pending["reconciled_at"] = core.now_iso()
            state["updated_at"] = pending["reconciled_at"]
            save_state(state_issue, state)
            audit(state_issue["number"], "AMBIGUOUS_APPLY_NO_START_TIME", {
                "operation_id": operation_id,
                "issue_number": issue_number,
                "reason": "Transport timed out but the Apps Script start time was not supplied; no automatic retry is safe.",
            })
            set_output("outcome", "AMBIGUOUS_REQUIRES_MANUAL_RECONCILIATION")
            print("UNDO_REDO_RECONCILIATION=AMBIGUOUS_REQUIRES_MANUAL_RECONCILIATION")
            fail("Apps Script execution start time is missing; pending is preserved and retry is blocked.")
        safe_after = int(execution_started_at) + 390
        wait_seconds = max(0, safe_after - int(time.time()))
        if wait_seconds:
            print("Waiting " + str(wait_seconds) + " seconds for the Apps Script maximum execution window to close before readback.")
            time.sleep(wait_seconds)
    import rollback_plan
    engine = rollback_plan.load_engine()
    _, observed_fingerprint = rollback_plan.drive_snapshot(engine)
    state, outcome = core.reconcile_pending(state, observed_fingerprint)
    save_state(state_issue, state)
    audit(state_issue["number"], "FAILED_APPLY_LIVE_READBACK", {
        "operation_id": operation_id,
        "issue_number": issue_number,
        "outcome": outcome,
        "observed_fingerprint": observed_fingerprint,
        "mdm_error": error[:500],
    })
    set_output("outcome", outcome)
    print("UNDO_REDO_RECONCILIATION=" + outcome)
    if outcome == "PARTIAL_STATE_BLOCKED":
        fail("Live Drive matches neither approved endpoint. Pending is preserved; Push and new Undo/Redo remain blocked.")


def cancel_unapplied() -> None:
    """Closing an unapproved owner Issue may cancel only its unchanged source state."""
    repo_check()
    event = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    original = event.get("issue") or {}
    if (event.get("action") != "closed"
            or event.get("repository", {}).get("full_name") != REPO
            or event.get("sender", {}).get("login") != OWNER
            or original.get("user", {}).get("login") != OWNER):
        fail("Safe cancellation requires an owner-closed Issue in this repository.")
    current = api_request("GET", f"/repos/{REPO}/issues/{original['number']}")
    if (current.get("state") != "closed" or current.get("user", {}).get("login") != OWNER
            or not current.get("title", "").startswith("[ROLLBACK PLAN]")):
        fail("Cancellation Issue identity changed.")
    fields = parse_fields(current.get("body") or "")
    if (fields.get("SERVICE_BRIDGE_STATUS") != "PREVIEW_READY"
            or fields.get("UNDO_REDO_ACTION") not in {"UNDO", "REDO"}
            or any(key in fields for key in ("SERVICE_BRIDGE_APPROVE_BATCH",
                   "SERVICE_BRIDGE_APPROVED_PLAN_HASH", "SERVICE_BRIDGE_CONFIRM", "SERVICE_BRIDGE_APPROVAL_SOURCE"))):
        fail("Only an unapproved PREVIEW_READY operation may be cancelled.")
    state_issue, state = load_state_issue()
    pending = state.get("pending")
    if (not pending or pending.get("issue_number") != current["number"]
            or pending.get("operation_id") != fields.get("UNDO_REDO_OPERATION_ID")
            or pending.get("action") != fields.get("UNDO_REDO_ACTION")
            or pending.get("source_fingerprint") != fields.get("UNDO_REDO_SOURCE_FINGERPRINT")
            or pending.get("target_fingerprint") != fields.get("UNDO_REDO_TARGET_FINGERPRINT")):
        fail("Cancellation does not match the active pending operation.")
    import rollback_plan
    _, observed = rollback_plan.drive_snapshot(rollback_plan.load_engine())
    state = core.cancel_pending(state, observed)
    save_state(state_issue, state)
    audit(state_issue["number"], "OWNER_CANCELLED_UNAPPLIED", {
        "issue_number": current["number"], "operation_id": pending["operation_id"],
        "observed_fingerprint": observed,
    })
    print("UNDO_REDO_PENDING=OWNER_CANCELLED_UNAPPLIED")


def recover_pending() -> None:
    repo_check()
    issue, state = load_state_issue()
    pending = state.get("pending")
    if not pending:
        print("UNDO_REDO_PENDING=NONE")
        return
    now = core.now_iso()
    if core.parse_time(now) < core.parse_time(pending["expires_at"]):
        print("UNDO_REDO_PENDING=NOT_EXPIRED")
        return
    import rollback_plan
    engine = rollback_plan.load_engine()
    _, live_fingerprint = rollback_plan.drive_snapshot(engine)
    if live_fingerprint == pending["source_fingerprint"]:
        state = core.cancel_pending(state, live_fingerprint, now)
        save_state(issue, state)
        audit(issue["number"], "EXPIRED_PENDING_CANCELLED", {
            "operation_id": pending["operation_id"],
            "reason": "Pending operation expired and live Drive still matches the original source state.",
            "fingerprint": live_fingerprint,
        })
        print("UNDO_REDO_PENDING=EXPIRED_CANCELLED")
    elif live_fingerprint == pending["target_fingerprint"]:
        print("UNDO_REDO_PENDING=TARGET_APPLIED_AWAITING_PUSH")
    else:
        fail("Expired pending operation has a third Drive state; manual reconciliation is required.")


def prune() -> None:
    repo_check()
    issue = find_state_issue(create=False)
    if issue is None:
        print("UNDO_REDO_PRUNE=NO_STATE")
        return
    state = extract_state(issue.get("body") or "")
    before = len(state["states"])
    state = core.prune_state(state)
    save_state(issue, state)
    cutoff = core.parse_time(core.now_iso()).timestamp() - core.RETENTION_DAYS * 86400
    page = 1
    deleted = 0
    while page <= 20:
        comments = api_request("GET", f"/repos/{REPO}/issues/{issue['number']}/comments?per_page=100&page={page}")
        if not comments:
            break
        for comment in comments:
            if AUDIT_MARKER not in (comment.get("body") or ""):
                continue
            created = comment.get("created_at")
            if created and __import__("datetime").datetime.fromisoformat(created.replace("Z", "+00:00")).timestamp() < cutoff:
                api_request("DELETE", f"/repos/{REPO}/issues/comments/{comment['id']}")
                deleted += 1
        if len(comments) < 100:
            break
        page += 1
    print("UNDO_REDO_STATES_PRUNED=" + str(before - len(state["states"])))
    print("UNDO_REDO_AUDIT_COMMENTS_DELETED=" + str(deleted))


def main() -> None:
    if len(sys.argv) < 2:
        fail("Usage: undo_redo.py prepare|reserve-callback|pre-sync <fingerprint>|record-sync|reconcile-failed|recover-pending|prune")
    command = sys.argv[1]
    if command == "prepare":
        prepare()
    elif command == "reserve-callback":
        reserve_callback()
    elif command == "pre-sync" and len(sys.argv) == 3:
        pre_sync(sys.argv[2])
    elif command == "record-sync":
        record_sync()
    elif command == "reconcile-failed":
        reconcile_failed()
    elif command == "cancel-unapplied":
        cancel_unapplied()
    elif command == "recover-pending":
        recover_pending()
    elif command == "prune":
        prune()
    else:
        fail("Unsupported Undo/Redo command.")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        print("ERROR: " + type(exc).__name__ + ": " + str(exc), file=sys.stderr)
        raise SystemExit(1)
