"""Pure Undo/Redo state transitions for GitHub-managed Drive file snapshots."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

SCHEMA_VERSION = 1
RETENTION_DAYS = 90
PENDING_HOURS = 24
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA64 = re.compile(r"^[0-9a-f]{64}$")


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_time(value: str) -> datetime:
    if not isinstance(value, str) or not value:
        raise ValueError("Timestamp is missing.")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def canonical_records(records: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not isinstance(records, dict):
        raise ValueError("File records must be an object.")
    result: dict[str, dict[str, Any]] = {}
    for path, record in sorted(records.items()):
        if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path or any(x in ("", ".", "..") for x in path.split("/")):
            raise ValueError("Unsafe file path in state fingerprint.")
        if not isinstance(record, dict):
            raise ValueError("Invalid file record: " + path)
        sha = str(record.get("sha256", "")).lower()
        if not SHA64.fullmatch(sha):
            raise ValueError("Invalid SHA-256 in file record: " + path)
        try:
            size = int(record.get("size"))
        except (TypeError, ValueError):
            raise ValueError("Invalid file size in file record: " + path)
        if size < 0:
            raise ValueError("Negative file size in file record: " + path)
        mime = str(record.get("mime_type") or "application/octet-stream").strip().lower()
        if not mime or len(mime) > 255:
            raise ValueError("Invalid MIME type in file record: " + path)
        result[path] = {"sha256": sha, "size": size, "mime_type": mime}
    return result


def fingerprint_records(records: dict[str, dict[str, Any]]) -> str:
    payload = json.dumps(canonical_records(records), ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _entry(fingerprint: str, commit_sha: str, file_count: int, now: str, manifest_blob_sha: str = "") -> dict[str, Any]:
    if not SHA64.fullmatch(fingerprint):
        raise ValueError("Invalid state fingerprint.")
    if not SHA40.fullmatch(commit_sha):
        raise ValueError("Invalid Git Commit SHA.")
    return {
        "fingerprint": fingerprint,
        "commit_sha": commit_sha,
        "latest_commit_sha": commit_sha,
        "manifest_blob_sha": manifest_blob_sha,
        "file_count": int(file_count),
        "first_seen_at": now,
        "last_seen_at": now,
    }


def new_state(repo: str, branch: str, commit_sha: str, records: dict[str, dict[str, Any]], manifest_blob_sha: str = "", now: str | None = None) -> dict[str, Any]:
    stamp = now or now_iso()
    fp = fingerprint_records(records)
    return {
        "schema_version": SCHEMA_VERSION,
        "repository": repo,
        "branch": branch,
        "created_at": stamp,
        "updated_at": stamp,
        "retention_days": RETENTION_DAYS,
        "states": [_entry(fp, commit_sha, len(records), stamp, manifest_blob_sha)],
        "cursor": 0,
        "current_fingerprint": fp,
        "pending": None,
        "audit": [{"at": stamp, "action": "BASELINE", "fingerprint": fp, "commit_sha": commit_sha}],
    }


def validate_state(state: dict[str, Any], repo: str | None = None) -> None:
    if not isinstance(state, dict) or state.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported Undo/Redo state schema.")
    if repo and state.get("repository") != repo:
        raise ValueError("Undo/Redo state repository mismatch.")
    states = state.get("states")
    cursor = state.get("cursor")
    if not isinstance(states, list) or not states or not isinstance(cursor, int) or cursor < 0 or cursor >= len(states):
        raise ValueError("Undo/Redo stack or cursor is invalid.")
    for item in states:
        if not isinstance(item, dict) or not SHA64.fullmatch(str(item.get("fingerprint", ""))):
            raise ValueError("Undo/Redo stack contains an invalid fingerprint.")
        if not SHA40.fullmatch(str(item.get("commit_sha", ""))) or not SHA40.fullmatch(str(item.get("latest_commit_sha", ""))):
            raise ValueError("Undo/Redo stack contains an invalid Commit SHA.")
        parse_time(item.get("first_seen_at", ""))
        parse_time(item.get("last_seen_at", ""))
    if state.get("current_fingerprint", states[cursor]["fingerprint"]) != states[cursor]["fingerprint"]:
        raise ValueError("Undo/Redo current fingerprint does not match the cursor.")
    pending = state.get("pending")
    if pending is not None:
        if not isinstance(pending, dict) or pending.get("action") not in {"UNDO", "REDO"}:
            raise ValueError("Undo/Redo pending operation is invalid.")
        if not SHA64.fullmatch(str(pending.get("source_fingerprint", ""))) or not SHA64.fullmatch(str(pending.get("target_fingerprint", ""))):
            raise ValueError("Undo/Redo pending fingerprints are invalid.")
        if not SHA40.fullmatch(str(pending.get("target_commit", ""))):
            raise ValueError("Undo/Redo pending target Commit is invalid.")
        if not isinstance(pending.get("source_index"), int) or not 0 <= pending["source_index"] < len(states):
            raise ValueError("Undo/Redo pending source index is invalid.")
        if not isinstance(pending.get("target_index"), int) or not 0 <= pending["target_index"] < len(states):
            raise ValueError("Undo/Redo pending target index is invalid.")


def prune_state(state: dict[str, Any], now: str | None = None) -> dict[str, Any]:
    validate_state(state)
    stamp = now or now_iso()
    cutoff = parse_time(stamp) - timedelta(days=RETENTION_DAYS)
    cursor = state["cursor"]
    protected = {cursor}
    pending = state.get("pending")
    if pending:
        protected.add(int(pending["target_index"]))
        protected.add(int(pending["source_index"]))
    keep = []
    for index, item in enumerate(state["states"]):
        if index in protected or parse_time(item["last_seen_at"]) >= cutoff:
            keep.append(index)
    new_cursor = keep.index(cursor)
    remap = {old: new for new, old in enumerate(keep)}
    state["states"] = [state["states"][i] for i in keep]
    state["cursor"] = new_cursor
    if pending:
        pending["target_index"] = remap[pending["target_index"]]
        pending["source_index"] = remap[pending["source_index"]]
    state["audit"] = [x for x in state.get("audit", []) if parse_time(x.get("at", "")) >= cutoff]
    state["updated_at"] = stamp
    state["current_fingerprint"] = state["states"][state["cursor"]]["fingerprint"]
    validate_state(state)
    return state


def target_for(state: dict[str, Any], action: str, current_fingerprint: str) -> tuple[int, dict[str, Any]]:
    validate_state(state)
    action = action.upper()
    if action not in {"UNDO", "REDO"}:
        raise ValueError("Action must be UNDO or REDO.")
    current = state["states"][state["cursor"]]
    if current["fingerprint"] != current_fingerprint:
        raise ValueError("Git main file state does not match the Undo/Redo cursor.")
    target_index = state["cursor"] - 1 if action == "UNDO" else state["cursor"] + 1
    if target_index < 0:
        raise ValueError("Nothing to Undo.")
    if target_index >= len(state["states"]):
        raise ValueError("Nothing to Redo.")
    return target_index, state["states"][target_index]


def begin_move(state: dict[str, Any], action: str, operation_id: str, issue_number: int, target_commit: str,
               source_fingerprint: str, target_fingerprint: str, now: str | None = None) -> dict[str, Any]:
    stamp = now or now_iso()
    validate_state(state)
    if state.get("pending"):
        raise ValueError("Another Undo/Redo operation is already pending.")
    index, target = target_for(state, action, source_fingerprint)
    expected_sha = target.get("latest_commit_sha") or target["commit_sha"]
    if target_commit != expected_sha or target_fingerprint != target["fingerprint"]:
        raise ValueError("Undo/Redo target changed after PREVIEW resolution.")
    state["pending"] = {
        "operation_id": operation_id,
        "action": action.upper(),
        "issue_number": int(issue_number),
        "source_index": state["cursor"],
        "target_index": index,
        "source_fingerprint": source_fingerprint,
        "target_fingerprint": target_fingerprint,
        "target_commit": target_commit,
        "created_at": stamp,
        "expires_at": (parse_time(stamp) + timedelta(hours=PENDING_HOURS)).isoformat().replace("+00:00", "Z"),
    }
    state["updated_at"] = stamp
    state["current_fingerprint"] = source_fingerprint
    validate_state(state)
    return state


def complete_move(state: dict[str, Any], actual_fingerprint: str, pushed_commit: str, manifest_blob_sha: str = "", now: str | None = None) -> dict[str, Any]:
    stamp = now or now_iso()
    validate_state(state)
    pending = state.get("pending")
    if not pending:
        raise ValueError("No pending Undo/Redo operation exists.")
    if actual_fingerprint != pending["target_fingerprint"]:
        raise ValueError("Pushed Drive state does not match the approved Undo/Redo target.")
    if not SHA40.fullmatch(pushed_commit):
        raise ValueError("Pushed Commit SHA is invalid.")
    target_index = pending["target_index"]
    target = state["states"][target_index]
    state["cursor"] = target_index
    target["latest_commit_sha"] = pushed_commit
    target["manifest_blob_sha"] = manifest_blob_sha or target.get("manifest_blob_sha", "")
    target["last_seen_at"] = stamp
    state["current_fingerprint"] = actual_fingerprint
    state["pending"] = None
    state.setdefault("audit", []).append({
        "at": stamp, "action": pending["action"], "operation_id": pending["operation_id"],
        "issue_number": pending["issue_number"], "fingerprint": actual_fingerprint,
        "target_commit": pending["target_commit"], "pushed_commit": pushed_commit,
    })
    state["updated_at"] = stamp
    return prune_state(state, stamp)


def record_normal_push(state: dict[str, Any] | None, repo: str, branch: str, commit_sha: str,
                       records: dict[str, dict[str, Any]], manifest_blob_sha: str = "", now: str | None = None) -> dict[str, Any]:
    stamp = now or now_iso()
    fp = fingerprint_records(records)
    if state is None:
        return new_state(repo, branch, commit_sha, records, manifest_blob_sha, stamp)
    validate_state(state, repo)
    if state.get("pending"):
        return complete_move(state, fp, commit_sha, manifest_blob_sha, stamp)
    state = prune_state(state, stamp)
    current = state["states"][state["cursor"]]
    if current["fingerprint"] == fp:
        current["latest_commit_sha"] = commit_sha
        current["manifest_blob_sha"] = manifest_blob_sha or current.get("manifest_blob_sha", "")
        current["last_seen_at"] = stamp
        action = "SAME_STATE_COMMIT"
    else:
        if state["cursor"] < len(state["states"]) - 1:
            state["states"] = state["states"][:state["cursor"] + 1]
        state["states"].append(_entry(fp, commit_sha, len(records), stamp, manifest_blob_sha))
        state["cursor"] = len(state["states"]) - 1
        action = "NEW_FILE_STATE"
    state["current_fingerprint"] = fp
    state.setdefault("audit", []).append({"at": stamp, "action": action, "fingerprint": fp, "commit_sha": commit_sha})
    state["updated_at"] = stamp
    return prune_state(state, stamp)


def reconcile_pending(state: dict[str, Any], observed_fingerprint: str, now: str | None = None) -> tuple[dict[str, Any], str]:
    """Classify an uncertain APPLY by comparing live Drive with both approved endpoints."""
    stamp = now or now_iso()
    validate_state(state)
    pending = state.get("pending")
    if not pending:
        raise ValueError("No pending Undo/Redo operation exists.")
    if observed_fingerprint == pending["source_fingerprint"]:
        state = cancel_pending(state, observed_fingerprint, stamp)
        state["audit"][-1]["reason"] = "Live Drive still matches the approved source state after the failed/ambiguous MDM response."
        state["updated_at"] = stamp
        return state, "SOURCE_UNCHANGED_RETRY_ALLOWED"
    if observed_fingerprint == pending["target_fingerprint"]:
        pending["reconciliation"] = "TARGET_APPLIED_AWAITING_PUSH"
        pending["reconciled_at"] = stamp
        pending["observed_fingerprint"] = observed_fingerprint
        state.setdefault("audit", []).append({
            "at": stamp,
            "action": "TARGET_APPLIED_AFTER_UNCERTAIN_RESPONSE",
            "operation_id": pending["operation_id"],
            "issue_number": pending["issue_number"],
            "fingerprint": observed_fingerprint,
            "target_commit": pending["target_commit"],
        })
        state["updated_at"] = stamp
        state["current_fingerprint"] = pending["source_fingerprint"]
        validate_state(state)
        return state, "TARGET_APPLIED_AWAITING_PUSH"
    pending["reconciliation"] = "PARTIAL_STATE_BLOCKED"
    pending["reconciled_at"] = stamp
    pending["observed_fingerprint"] = observed_fingerprint
    state.setdefault("audit", []).append({
        "at": stamp,
        "action": "PARTIAL_STATE_REQUIRES_MANUAL_RECONCILIATION",
        "operation_id": pending["operation_id"],
        "issue_number": pending["issue_number"],
        "observed_fingerprint": observed_fingerprint,
        "source_fingerprint": pending["source_fingerprint"],
        "target_fingerprint": pending["target_fingerprint"],
    })
    state["updated_at"] = stamp
    validate_state(state)
    return state, "PARTIAL_STATE_BLOCKED"


def cancel_pending(state: dict[str, Any], observed_fingerprint: str, now: str | None = None) -> dict[str, Any]:
    stamp = now or now_iso()
    validate_state(state)
    pending = state.get("pending")
    if not pending:
        raise ValueError("No pending Undo/Redo operation exists.")
    if observed_fingerprint != pending["source_fingerprint"]:
        raise ValueError("Cannot cancel safely: live Drive is not at the original source state.")
    state["pending"] = None
    state["updated_at"] = stamp
    state["audit"].append({"at": stamp, "action": "CANCELLED", "operation_id": pending["operation_id"], "fingerprint": observed_fingerprint})
    return prune_state(state, stamp)
