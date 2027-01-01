#!/usr/bin/env python3
"""Validate MDM callback correlation and verify the exact batch in live Google Drive."""
from __future__ import annotations
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import drive_sync_v2 as drive

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from load_undo_redo_config import load as load_config
SERVICE_CONFIG = load_config()
REPO = os.environ.get("GITHUB_REPOSITORY", "local/test")
OWNER = REPO.split("/", 1)[0]
MDM_REPO = SERVICE_CONFIG["mdm_repository"]
SHA40 = re.compile(r"^[0-9a-f]{40}$", re.I)
SHA64 = re.compile(r"^[0-9a-f]{64}$", re.I)


def fail(message: str) -> None:
    raise ValueError(message)


def output(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as stream:
        if "\n" in value:
            delimiter = "SERVICE_BRIDGE_EOF"
            stream.write(f"{key}<<{delimiter}\n{value}\n{delimiter}\n")
        else:
            stream.write(f"{key}={value}\n")


def load_event() -> tuple[dict[str, Any], dict[str, Any]]:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
        event = json.load(stream)
    if event.get("repository", {}).get("full_name") != REPO or os.environ.get("GITHUB_REPOSITORY") != REPO:
        fail("Wrong callback repository")
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        fail("Callback verification must run on main")
    sender = event.get("sender") or {}
    login = str(sender.get("login", ""))
    if sender.get("type") != "Bot" or not login.startswith(OWNER + "-service-bridge") or not login.endswith("[bot]"):
        fail("Callback sender is not the installed Service Bridge GitHub App")
    payload = event.get("client_payload")
    if not isinstance(payload, dict) or payload.get("schema_version") != 1 or payload.get("source_repository") != MDM_REPO:
        fail("Invalid MDM callback envelope")
    return event, payload


def load_plan(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    plan_path = pathlib.Path(os.environ.get("ROLLBACK_PLAN_PATH", "rollback_plan.json"))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    source = payload.get("source") or {}
    artifact = payload.get("artifact") or {}
    ref = payload.get("plan") or {}
    if plan.get("repository") != REPO or plan.get("branch") != "main" or plan.get("status") != "PREVIEW_ONLY":
        fail("Planner artifact identity mismatch")
    if plan.get("planner_issue_number") != source.get("issue_number"):
        fail("Planner Issue number mismatch")
    if plan.get("request_id") != payload.get("request_id"):
        fail("request_id mismatch")
    if plan.get("target_commit") != ref.get("target_commit"):
        fail("target_commit mismatch")
    if plan.get("drive_folder_id") != ref.get("folder_id"):
        fail("Drive folder mismatch")
    fetched = subprocess.run(["git", "fetch", "origin", "main"], capture_output=True, text=True)
    if fetched.returncode != 0:
        fail("Could not refresh main for SHA verification")
    head = subprocess.run(["git", "rev-parse", "origin/main"], capture_output=True, text=True)
    if head.returncode != 0 or head.stdout.strip() != plan.get("current_head"):
        fail("Service main SHA changed after rollback planning")
    if ref.get("expected_head") != plan.get("current_head"):
        fail("Callback expected_head mismatch")
    batches = plan.get("batches") or []
    if payload.get("mode") == "PREVIEW":
        numbers = ref.get("batch_numbers")
        if not isinstance(numbers, list) or not numbers or any(not isinstance(n, int) or n < 1 or n > len(batches) for n in numbers):
            fail("Callback batch_numbers are invalid")
        if len(set(numbers)) != len(numbers):
            fail("Callback batch_numbers contain duplicates")
        for n in numbers:
            if batches[n - 1].get("batch_number") != n:
                fail("Planner batch numbering mismatch")
        selected = None
    else:
        n = ref.get("batch_number")
        if not isinstance(n, int) or n < 1 or n > len(batches):
            fail("Callback batch number is invalid")
        selected = batches[n - 1]
        if selected.get("batch_number") != n:
            fail("Batch number mismatch")
    if artifact.get("id") != int(os.environ["PLAN_ARTIFACT_ID"]):
        fail("Artifact ID mismatch")
    if artifact.get("digest") != os.environ["PLAN_ARTIFACT_DIGEST"]:
        fail("Artifact digest mismatch")
    return plan, selected


def verify_preview(payload: dict[str, Any], batch: dict[str, Any]) -> dict[str, Any]:
    result = payload.get("result") or {}
    if result.get("ok") is not True:
        fail("MDM PREVIEW callback reports failure: " + str(result.get("error", "unknown")))
    data = result.get("data") or {}
    request = batch["preview_request"]
    if data.get("mode") != "PREVIEW_ONLY" or data.get("folder_id") != request["folder_id"] or data.get("target_commit") != request["target_commit"]:
        fail("MDM PREVIEW identity mismatch")
    if not SHA64.fullmatch(str(data.get("batch_plan_hash", ""))):
        fail("MDM PREVIEW plan hash is invalid")
    expected_create = sorted((x["path"], x["sha256"], int(x["size"])) for x in request.get("create_files", []))
    actual_create = sorted((x["path"], x.get("sha256"), int(x.get("size", -1))) for x in data.get("create", []))
    expected_delete = sorted((x["path"], x["expected_sha256"]) for x in request.get("delete_files", []))
    actual_delete = sorted((x["path"], x.get("actual_sha256")) for x in data.get("delete", []))
    if expected_create != actual_create or expected_delete != actual_delete:
        fail("MDM PREVIEW exact CREATE/DELETE list differs from the service plan")
    return {"status": "PREVIEW_READY", "plan_hash": data["batch_plan_hash"],
            "create_count": len(actual_create), "delete_count": len(actual_delete),
            "create_paths": [x[0] for x in actual_create], "delete_paths": [x[0] for x in actual_delete]}


def verify_preview_all(payload: dict[str, Any], plan: dict[str, Any]) -> dict[str, Any]:
    result = payload.get("result") or {}
    if result.get("ok") is not True:
        fail("MDM PREVIEW callback reports failure: " + str(result.get("error", "unknown")))
    data = result.get("data") or {}
    entries = data.get("batches")
    expected_numbers = payload["plan"]["batch_numbers"]
    if not isinstance(entries, list) or [x.get("batch_number") for x in entries] != expected_numbers:
        fail("MDM PREVIEW callback batch list does not match the service plan")
    summaries = {}
    for entry in entries:
        n = entry["batch_number"]
        sub_payload = {"result": {"ok": True, "data": entry.get("result") or {}}}
        summaries[str(n)] = verify_preview(sub_payload, plan["batches"][n - 1])
    return {"status": "PREVIEW_READY", "batches": summaries}


def verify_drive_batch(payload: dict[str, Any], batch: dict[str, Any]) -> dict[str, Any]:
    result = payload.get("result") or {}
    if result.get("ok") is not True:
        fail("MDM APPLY callback reports failure: " + str(result.get("error", "unknown")))
    data = result.get("data") or {}
    request = batch["apply_request_template"]
    if data.get("mode") != "EXECUTED" or data.get("folder_id") != request["folder_id"] or data.get("target_commit") != request["target_commit"]:
        fail("MDM APPLY result identity mismatch")
    approved = os.environ.get("APPROVED_PLAN_HASH", "")
    if not SHA64.fullmatch(approved) or data.get("approved_plan_hash") != approved or data.get("batch_plan_hash") != approved:
        fail("MDM APPLY plan hash mismatch")

    current = drive.collect_files()
    verified_create = []
    for item in request.get("create_files", []):
        path = item["path"]
        meta = current.get(path)
        if not meta:
            fail("Created file is missing from Drive: " + path)
        url = drive.API + "/" + urllib.parse.quote(meta["id"], safe="") + "?alt=media"
        raw = drive.request_bytes(url, {"Authorization": "Bearer " + drive.TOKEN}, timeout=120)
        digest = hashlib.sha256(raw).hexdigest()
        expected_mime = str(item.get("mime_type") or "application/octet-stream").lower()
        actual_mime = str(meta.get("mime_type") or "application/octet-stream").lower()
        if digest != item["sha256"] or len(raw) != int(item["size"]) or actual_mime != expected_mime:
            fail("Created file SHA/size/MIME mismatch in Drive: " + path)
        verified_create.append(path)
    verified_delete = []
    verified_replace = []
    for item in request.get("delete_files", []):
        path = item["path"]
        if path in verified_create:
            # A replacement deletes the previous ID, then creates new verified bytes.
            actions = [x for x in data.get("completed", [])
                       if isinstance(x, dict) and x.get("path") == path]
            if ([x.get("action") for x in actions] != ["DELETE", "CREATE"]
                    or not actions[0].get("file_id")
                    or actions[0]["file_id"] == current[path]["id"]
                    or actions[1].get("file_id") != current[path]["id"]
                    or any(x.get("path") == path for x in data.get("skipped", []))):
                fail("Replacement action or Drive ID mismatch: " + path)
            verified_replace.append(path)
            continue
        if path in current:
            fail("Deleted file is still present in Drive: " + path)
        verified_delete.append(path)

    completed = data.get("completed") or []
    skipped = data.get("skipped") or []
    reported_actions = {(x.get("action"), x.get("path")) for x in completed + skipped if isinstance(x, dict)}
    for item in request.get("create_files", []):
        if ("CREATE", item["path"]) not in reported_actions:
            fail("MDM execution result omits approved CREATE action: " + item["path"])
    for item in request.get("delete_files", []):
        if ("DELETE", item["path"]) not in reported_actions:
            fail("MDM execution result omits approved DELETE action: " + item["path"])
    return {"status": "APPLY_VERIFIED", "verified_create": verified_create,
            "verified_replace": verified_replace, "verified_delete": verified_delete, "completed_count": len(completed),
            "skipped_count": len(skipped), "plan_hash": approved}


def main() -> None:
    event, payload = load_event()
    plan, batch = load_plan(payload)
    mode = payload.get("mode")
    if event.get("action") == "mdm.rollback.failed":
        result = payload.get("result") or {}
        fail("MDM execution failed: " + str(result.get("error", "unknown")))
    if mode == "PREVIEW" and event.get("action") != "mdm.rollback.preview":
        fail("Unexpected PREVIEW callback type")
    if mode == "APPLY" and event.get("action") != "mdm.rollback.applied":
        fail("Unexpected APPLY callback type")
    if mode == "PREVIEW":
        summary = verify_preview_all(payload, plan)
    elif mode == "APPLY":
        summary = verify_drive_batch(payload, batch)
    else:
        fail("Unsupported callback mode")

    source = payload["source"]
    artifact = payload["artifact"]
    ref = payload["plan"]
    values = {
        "status": summary["status"],
        "request_id": payload["request_id"],
        "artifact_id": str(artifact["id"]),
        "artifact_digest": artifact["digest"],
        "run_id": str(source["run_id"]),
        "target_commit": ref["target_commit"],
        "folder_id": ref["folder_id"],
        "expected_head": plan["current_head"],
        "batch_number": str(ref.get("batch_number", "")),
        "plan_hash": summary.get("plan_hash", ""),
        "batch_summaries": json.dumps(summary.get("batches", {}), ensure_ascii=False, separators=(",", ":")),
        "summary": json.dumps(summary, ensure_ascii=False, separators=(",", ":")),
    }
    for key, value in values.items():
        output(key, value)
    print(json.dumps(values, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
