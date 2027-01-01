#!/usr/bin/env python3
"""Service-neutral client for the shared Service -> Master Drive Manager bridge."""
from __future__ import annotations
import json
import os
import re
import sys
import urllib.error
import urllib.request
import pathlib
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from load_undo_redo_config import load as load_config
SERVICE_CONFIG = load_config()
REPO = os.environ.get("GITHUB_REPOSITORY", "local/test")
OWNER = REPO.split("/", 1)[0]
MDM_REPO = SERVICE_CONFIG["mdm_repository"]
BEGIN = "<!-- SERVICE_BRIDGE_STATE_BEGIN -->"
END = "<!-- SERVICE_BRIDGE_STATE_END -->"
SHA40 = re.compile(r"^[0-9a-f]{40}$", re.I)
SHA64 = re.compile(r"^[0-9a-f]{64}$", re.I)
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$", re.I)


def fail(message: str) -> None:
    raise ValueError(message)


def read_event() -> dict[str, Any]:
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
        event = json.load(stream)
    if event.get("repository", {}).get("full_name") != REPO or os.environ.get("GITHUB_REPOSITORY") != REPO:
        fail("Wrong repository")
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        fail("Service Bridge may run only from main")
    return event


def parse_fields(body: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in body.splitlines():
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            if key in result:
                fail("Duplicate field: " + key)
            result[key] = value.strip()
    return result


def state_fields(body: str) -> dict[str, str]:
    if body.count(BEGIN) != 1 or body.count(END) != 1:
        fail("Service Bridge state block missing or duplicated")
    raw = body.split(BEGIN, 1)[1].split(END, 1)[0]
    return parse_fields(raw)


def api_dispatch(payload: dict[str, Any]) -> None:
    token = os.environ.get("GH_APP_TOKEN", "")
    if not token:
        fail("GH_APP_TOKEN is missing")
    data = json.dumps({"event_type": "service-rollback.v1", "client_payload": payload}, separators=(",", ":")).encode()
    request = urllib.request.Request(
        "https://api.github.com/repos/" + MDM_REPO + "/dispatches",
        data=data,
        headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
                 "User-Agent": "shared-service-bridge/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            if response.status not in (200, 201, 202, 204):
                fail("MDM dispatch rejected; HTTP " + str(response.status))
    except urllib.error.HTTPError as exc:
        fail("MDM dispatch rejected; HTTP " + str(exc.code))
    except Exception as exc:
        raise RuntimeError("MDM dispatch transport failed: " + type(exc).__name__) from None


def preview() -> None:
    event = read_event()
    issue = event.get("issue") or {}
    if event.get("action") != "opened" or event.get("sender", {}).get("login") != OWNER or issue.get("user", {}).get("login") != OWNER:
        fail("Only the repository owner may open a rollback plan")
    if not str(issue.get("title", "")).startswith("[ROLLBACK PLAN]"):
        fail("Issue title must start with [ROLLBACK PLAN]")
    plan_path = os.environ.get("ROLLBACK_PLAN_PATH", "rollback_plan.json")
    with open(plan_path, encoding="utf-8") as stream:
        plan = json.load(stream)
    if plan.get("status") != "PREVIEW_ONLY" or plan.get("repository") != REPO or plan.get("branch") != "main":
        fail("Planner artifact identity mismatch")
    request_id = plan.get("request_id")
    target_commit = plan.get("target_commit")
    current_head = plan.get("current_head")
    folder_id = plan.get("drive_folder_id")
    if not UUID_RE.fullmatch(str(request_id or "")) or not SHA40.fullmatch(str(target_commit or "")) or not SHA40.fullmatch(str(current_head or "")):
        fail("Planner artifact identifiers are invalid")
    if folder_id != SERVICE_CONFIG["drive_folder_id"]:
        fail("Planner artifact Drive folder mismatch")
    artifact_id = int(os.environ["PLAN_ARTIFACT_ID"])
    artifact_digest = os.environ["PLAN_ARTIFACT_DIGEST"].strip()
    if re.fullmatch(r"[0-9a-f]{64}", artifact_digest, re.I):
        artifact_digest = "sha256:" + artifact_digest
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", artifact_digest, re.I):
        fail("Planner artifact digest is invalid")
    batches = plan.get("batches")
    if not isinstance(batches, list) or not batches:
        fail("Planner artifact has no batches")
    batch_numbers = []
    for index, batch in enumerate(batches, start=1):
        n = batch.get("batch_number")
        if not isinstance(n, int) or n != index:
            fail("Planner batch numbering is invalid")
        batch_numbers.append(n)
    payload = {
        "schema_version": 1,
        "mode": "PREVIEW",
        "source": {"repository": REPO, "repository_name": REPO.split("/", 1)[1],
                   "issue_number": int(issue["number"]), "run_id": int(os.environ["GITHUB_RUN_ID"])},
        "artifact": {"id": artifact_id, "digest": artifact_digest},
        "plan": {"request_id": request_id, "target_commit": target_commit, "expected_head": current_head,
                 "folder_id": folder_id, "batch_numbers": batch_numbers},
        "approval": {},
    }
    api_dispatch(payload)
    print(json.dumps({"dispatched": 1, "batches": len(batch_numbers), "mode": "PREVIEW", "request_id": request_id}, ensure_ascii=False))


def apply() -> None:
    event = read_event()
    issue = event.get("issue") or {}
    if event.get("action") != "edited" or event.get("sender", {}).get("login") != OWNER or issue.get("user", {}).get("login") != OWNER:
        fail("APPLY requires a direct edit by the repository owner")
    if not str(issue.get("title", "")).startswith("[ROLLBACK PLAN]"):
        fail("Issue title must start with [ROLLBACK PLAN]")
    previous_body = (((event.get("changes") or {}).get("body") or {}).get("from") or "")
    current_body = issue.get("body") or ""
    previous = state_fields(previous_body)
    current = state_fields(current_body)
    current_fields = parse_fields(current_body)
    if previous.get("SERVICE_BRIDGE_STATUS") != "PREVIEW_READY":
        fail("Previous Issue body was not in PREVIEW_READY state")
    batch_number = current_fields.get("SERVICE_BRIDGE_APPROVE_BATCH", "")
    if not batch_number.isdigit() or int(batch_number) < 1:
        fail("SERVICE_BRIDGE_APPROVE_BATCH must identify one previewed batch")
    n = int(batch_number)
    prefix = f"SERVICE_BRIDGE_BATCH_{n}_"
    expected = {
        "SERVICE_BRIDGE_REQUEST_ID": previous.get("SERVICE_BRIDGE_REQUEST_ID"),
        "SERVICE_BRIDGE_ARTIFACT_ID": previous.get("SERVICE_BRIDGE_ARTIFACT_ID"),
        "SERVICE_BRIDGE_ARTIFACT_DIGEST": previous.get("SERVICE_BRIDGE_ARTIFACT_DIGEST"),
        "SERVICE_BRIDGE_RUN_ID": previous.get("SERVICE_BRIDGE_RUN_ID"),
        "SERVICE_BRIDGE_TARGET_COMMIT": previous.get("SERVICE_BRIDGE_TARGET_COMMIT"),
        "SERVICE_BRIDGE_FOLDER_ID": previous.get("SERVICE_BRIDGE_FOLDER_ID"),
        "SERVICE_BRIDGE_EXPECTED_HEAD": previous.get("SERVICE_BRIDGE_EXPECTED_HEAD"),
        prefix + "STATUS": "PREVIEW_READY",
        prefix + "PLAN_HASH": previous.get(prefix + "PLAN_HASH"),
    }
    for key, value in expected.items():
        if not value or current.get(key) != value:
            fail("Service Bridge approval changed or omitted state field: " + key)
    plan_hash = current.get(prefix + "PLAN_HASH", "")
    if not SHA64.fullmatch(plan_hash):
        fail("Previewed batch plan hash is missing")
    approved_hash = current_fields.get("SERVICE_BRIDGE_APPROVED_PLAN_HASH", "")
    confirm = current_fields.get("SERVICE_BRIDGE_CONFIRM", "")
    expected_confirm = "APPLY " + current["SERVICE_BRIDGE_FOLDER_ID"] + " " + plan_hash[:12]
    if approved_hash != plan_hash or confirm != expected_confirm:
        fail("Explicit APPLY approval, plan hash or confirmation phrase mismatch")
    payload = {
        "schema_version": 1,
        "mode": "APPLY",
        "source": {"repository": REPO, "repository_name": REPO.split("/", 1)[1], "issue_number": int(issue["number"]), "run_id": int(current["SERVICE_BRIDGE_RUN_ID"])},
        "artifact": {"id": int(current["SERVICE_BRIDGE_ARTIFACT_ID"]), "digest": current["SERVICE_BRIDGE_ARTIFACT_DIGEST"]},
        "plan": {"request_id": current["SERVICE_BRIDGE_REQUEST_ID"], "target_commit": current["SERVICE_BRIDGE_TARGET_COMMIT"],
                 "expected_head": current["SERVICE_BRIDGE_EXPECTED_HEAD"],
                 "folder_id": current["SERVICE_BRIDGE_FOLDER_ID"], "batch_number": n},
        "approval": {"approved_plan_hash": approved_hash, "confirm": confirm},
    }
    api_dispatch(payload)
    print(json.dumps({"dispatched": True, "mode": "APPLY", "request_id": payload["plan"]["request_id"], "batch_number": n}, ensure_ascii=False))


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1] not in {"preview", "apply"}:
        fail("Usage: service_bridge_dispatch.py preview|apply")
    if sys.argv[1] == "preview":
        preview()
    else:
        apply()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("ERROR: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
