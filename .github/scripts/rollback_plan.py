#!/usr/bin/env python3
"""Read-only Git target_commit to Drive rollback planner; never mutates Drive or Git."""
from concurrent.futures import ThreadPoolExecutor
from time import perf_counter

import hashlib, importlib.util, json, os, pathlib, re, subprocess, sys, tempfile, uuid
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from load_undo_redo_config import load as load_config
SERVICE_CONFIG = load_config()
from rollback_plan_core import (REPO, OWNER, fail, git, safe_path, parse_paths, load_engine, tree, tree_paths,
    read_manifest, files_for, secret_scan, diff_files, make_batches)
import undo_redo_core

def apply_prepared_undo_redo_fields(fields, env=None):
    """Replace the original UNDO_REDO selector with validated prepare-step outputs."""
    action = fields.get("UNDO_REDO_ACTION", "").strip().upper()
    if not action:
        return dict(fields)
    if action not in {"UNDO", "REDO"} or fields.get("TARGET_COMMIT", "").strip().lower() != "undo_redo":
        fail("Stateful Undo/Redo request must start with UNDO_REDO_ACTION and TARGET_COMMIT=UNDO_REDO.")
    source = os.environ if env is None else env
    names = {
        "UNDO_REDO_ACTION": "UNDO_REDO_PREPARED_ACTION",
        "TARGET_COMMIT": "UNDO_REDO_PREPARED_TARGET_COMMIT",
        "EXPECTED_HEAD": "UNDO_REDO_PREPARED_EXPECTED_HEAD",
        "UNDO_REDO_OPERATION_ID": "UNDO_REDO_PREPARED_OPERATION_ID",
        "UNDO_REDO_SOURCE_FINGERPRINT": "UNDO_REDO_PREPARED_SOURCE_FINGERPRINT",
        "UNDO_REDO_TARGET_FINGERPRINT": "UNDO_REDO_PREPARED_TARGET_FINGERPRINT",
        "UNDO_REDO_STATE_ISSUE_NUMBER": "UNDO_REDO_PREPARED_STATE_ISSUE_NUMBER",
    }
    prepared = {key: str(source.get(env_name, "")).strip() for key, env_name in names.items()}
    if any(not value for value in prepared.values()):
        fail("Stateful Undo/Redo planner handoff outputs are missing.")
    if prepared["UNDO_REDO_ACTION"].upper() != action:
        fail("Stateful Undo/Redo planner handoff action mismatch.")
    if not re.fullmatch(r"[0-9a-f]{40}", prepared["TARGET_COMMIT"].lower()):
        fail("Stateful Undo/Redo prepared target commit is invalid.")
    if not re.fullmatch(r"[0-9a-f]{40}", prepared["EXPECTED_HEAD"].lower()):
        fail("Stateful Undo/Redo prepared expected head is invalid.")
    if not re.fullmatch(r"[0-9a-f]{32}", prepared["UNDO_REDO_OPERATION_ID"]):
        fail("Stateful Undo/Redo prepared operation ID is invalid.")
    if not re.fullmatch(r"[0-9a-f]{64}", prepared["UNDO_REDO_SOURCE_FINGERPRINT"]):
        fail("Stateful Undo/Redo prepared source fingerprint is invalid.")
    if not re.fullmatch(r"[0-9a-f]{64}", prepared["UNDO_REDO_TARGET_FINGERPRINT"]):
        fail("Stateful Undo/Redo prepared target fingerprint is invalid.")
    if not re.fullmatch(r"[1-9][0-9]*", prepared["UNDO_REDO_STATE_ISSUE_NUMBER"]):
        fail("Stateful Undo/Redo prepared state Issue number is invalid.")
    resolved = dict(fields)
    resolved.update(prepared)
    return resolved


def request():
    if os.getenv("GITHUB_EVENT_NAME") != "issues":
        fail("Create a new [ROLLBACK PLAN] Issue; only issues.opened is accepted.")
    try:
        e = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    except Exception:
        fail("Issue event payload is missing or invalid.")
    i = e.get("issue") or {}
    if e.get("action") != "opened" or e.get("repository", {}).get("full_name") != REPO:
        fail("Wrong event or repository.")
    if e.get("sender", {}).get("login") != OWNER or i.get("user", {}).get("login") != OWNER:
        fail("Only the repository owner may start a rollback plan.")
    if i.get("pull_request") or not str(i.get("title", "")).startswith("[ROLLBACK PLAN]"):
        fail("Issue title must start with [ROLLBACK PLAN].")
    fields = {}
    for line in (i.get("body") or "").splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", k):
            if k in fields:
                fail("Duplicate control field: " + k)
            fields[k] = v.strip()
    requested_target = fields.get("TARGET_COMMIT", "").strip().lower()
    action = fields.get("UNDO_REDO_ACTION", "").upper()
    if action:
        fields = apply_prepared_undo_redo_fields(fields)
    head = fields.get("EXPECTED_HEAD", "").lower()
    if requested_target == "previous":
        snapshots = git("log", "-n", "2", "--format=%H", "--", ".drive-sync-manifest.json").splitlines()
        if len(snapshots) < 2:
            fail("No previous Drive Sync snapshot exists in Git history.")
        target = snapshots[1].strip().lower()
        if not re.fullmatch(r"[0-9a-f]{40}", target):
            fail("Previous Drive Sync snapshot resolution returned an invalid SHA.")
    elif requested_target == "undo_redo" and action:
        target = fields.get("TARGET_COMMIT", "").strip().lower()
    else:
        target = requested_target
    if not re.fullmatch(r"[0-9a-f]{40}", target):
        fail("TARGET_COMMIT must be PREVIOUS, UNDO_REDO with valid prepare outputs, or a full 40-character SHA.")
    if head and not re.fullmatch(r"[0-9a-f]{40}", head):
        fail("EXPECTED_HEAD must be a full 40-character SHA.")
    operation_id = fields.get("UNDO_REDO_OPERATION_ID", "")
    source_fingerprint = fields.get("UNDO_REDO_SOURCE_FINGERPRINT", "")
    target_fingerprint = fields.get("UNDO_REDO_TARGET_FINGERPRINT", "")
    if action and (action not in {"UNDO", "REDO"} or not re.fullmatch(r"[0-9a-f]{32}", operation_id)
                   or not re.fullmatch(r"[0-9a-f]{64}", source_fingerprint)
                   or not re.fullmatch(r"[0-9a-f]{64}", target_fingerprint)):
        fail("Undo/Redo control fields are incomplete or invalid.")
    return {"issue": int(i["number"]), "target": target, "requested_target": requested_target, "head": head or None,
            "required_current": parse_paths(fields.get("REQUIRED_CURRENT_PATHS", "")),
            "required_target": parse_paths(fields.get("REQUIRED_TARGET_PATHS", "")),
            "required_absent": parse_paths(fields.get("REQUIRED_ABSENT_TARGET_PATHS", "")),
            "expected_create": parse_paths(fields.get("EXPECTED_CREATE_PATHS", "")) if "EXPECTED_CREATE_PATHS" in fields else None,
            "expected_delete": parse_paths(fields.get("EXPECTED_DELETE_PATHS", "")) if "EXPECTED_DELETE_PATHS" in fields else None,
            "undo_redo_action": action, "undo_redo_operation_id": operation_id,
            "undo_redo_source_fingerprint": source_fingerprint, "undo_redo_target_fingerprint": target_fingerprint}


def drive_snapshot(engine):
    """Read and hash the live Master Drive inventory without mutating Drive."""
    started = perf_counter()
    before = engine.collect_files()
    listed = perf_counter()
    token = os.environ["ACCESS_TOKEN"]

    def read_file(item):
        path, meta = item
        url = engine.API + "/" + engine.urllib.parse.quote(meta["id"], safe="") + "?alt=media"
        data = engine.request_bytes(url, {"Authorization": "Bearer " + token}, timeout=120)
        if meta.get("size") is not None and len(data) != meta["size"]:
            fail("Drive download size changed during rollback planning: " + path)
        expected_md5 = meta.get("md5_checksum")
        if expected_md5 and hashlib.md5(data, usedforsecurity=False).hexdigest() != expected_md5:
            fail("Drive download MD5 mismatch during rollback planning: " + path)
        return path, {
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "mime_type": meta.get("mime_type") or "application/octet-stream",
            "bytes": data,
        }

    with ThreadPoolExecutor(max_workers=4) as workers:
        current = dict(workers.map(read_file, sorted(before.items())))
    downloaded = perf_counter()
    after = engine.collect_files()
    def stable_view(items):
        return sorted((p, m.get("id"), m.get("size"), m.get("md5_checksum"),
                       m.get("modified_time"), m.get("version")) for p, m in items.items())
    if stable_view(before) != stable_view(after):
        fail("Drive inventory changed during rollback planning; retry with a fresh plan.")
    fingerprint = undo_redo_core.fingerprint_records(current)
    finished = perf_counter()
    print(
        f"ROLLBACK_SNAPSHOT_TIMING files={len(current)} workers=4 "
        f"inventory_seconds={listed - started:.3f} "
        f"download_seconds={downloaded - listed:.3f} "
        f"recheck_seconds={finished - downloaded:.3f}"
    )
    return current, fingerprint


def main():
    if os.getenv("GITHUB_REPOSITORY") != REPO or not os.getenv("ACCESS_TOKEN") or not os.getenv("DRIVE_FOLDER_ID"):
        fail("Wrong repository or missing read-only Drive WIF configuration.")
    req = request()
    engine = load_engine()
    git("fetch", "origin", "main")
    head, remote = git("rev-parse", "HEAD").strip(), git("rev-parse", "origin/main").strip()
    if head != remote or (req["head"] and req["head"] != head):
        fail("Expected/current main SHA mismatch; create a fresh rollback plan.")
    target = req["target"]
    git("cat-file", "-e", target + "^{commit}")
    if subprocess.run(["git", "merge-base", "--is-ancestor", target, head], check=False).returncode:
        fail("Target commit must be an ancestor of current main.")

    cur_tree, tgt_tree = tree(head), tree(target)
    cur_paths, tgt_paths = tree_paths(head), tree_paths(target)
    cur_manifest = read_manifest(head, cur_paths, cur_tree, engine)
    tgt_manifest = read_manifest(target, tgt_paths, tgt_tree, engine)
    current_drive, drive_fingerprint = drive_snapshot(engine)

    for p in req["required_current"]:
        if p not in current_drive:
            fail("Required current Drive path missing: " + p)
    for p in req["required_target"]:
        if p not in tgt_manifest:
            fail("Required target path missing: " + p)
    for p in req["required_absent"]:
        if p in tgt_manifest:
            fail("Path must be absent from target manifest: " + p)

    target_files = files_for(target, tgt_tree, tgt_manifest)
    secret_scan(target_files, engine)
    target_state_fingerprint = undo_redo_core.fingerprint_records(target_files)
    if req["undo_redo_action"]:
        if drive_fingerprint != req["undo_redo_source_fingerprint"]:
            fail("Live Drive file state differs from the current Undo/Redo state; no mutation performed.")
        if target_state_fingerprint != req["undo_redo_target_fingerprint"]:
            fail("Target Commit file state differs from the selected Undo/Redo state; no mutation performed.")
    creates, deletes = diff_files(current_drive, target_files)
    create_paths = sorted(x["path"] for x in creates)
    delete_paths = sorted(x["path"] for x in deletes)
    if req["expected_create"] is not None and create_paths != req["expected_create"]:
        fail("Live Drive-to-target CREATE list differs from EXPECTED_CREATE_PATHS; no mutation performed.")
    if req["expected_delete"] is not None and delete_paths != req["expected_delete"]:
        fail("Live Drive-to-target DELETE list differs from EXPECTED_DELETE_PATHS; no mutation performed.")
    if not creates and not deletes:
        fail("Drive already matches target commit; no rollback changes.")

    git("fetch", "origin", "main")
    if git("rev-parse", "origin/main").strip() != head:
        fail("main changed during rollback planning; create a fresh plan.")

    batches = make_batches(creates, deletes, os.environ["DRIVE_FOLDER_ID"],
                           os.getenv("DRIVE_FOLDER_NAME", SERVICE_CONFIG["drive_folder_name"]),
                           os.getenv("PROJECT_NAME", SERVICE_CONFIG["project_name"]), target)
    plan = {
        "schema_version": 1, "status": "PREVIEW_ONLY", "repository": REPO, "branch": "main",
        "request_id": str(uuid.uuid4()), "drive_folder_id": os.environ["DRIVE_FOLDER_ID"],
        "planner_issue_number": req["issue"], "current_head": head, "target_commit": target,
        "current_tree_sha": git("rev-parse", head + "^{tree}").strip(),
        "target_tree_sha": git("rev-parse", target + "^{tree}").strip(),
        "current_drive_snapshot": {"managed_file_count": len(current_drive), "content_fingerprint": drive_fingerprint},
        "target_state_fingerprint": target_state_fingerprint,
        "undo_redo": ({"action": req["undo_redo_action"], "operation_id": req["undo_redo_operation_id"],
                       "source_fingerprint": req["undo_redo_source_fingerprint"],
                       "target_fingerprint": req["undo_redo_target_fingerprint"]} if req["undo_redo_action"] else None),
        "counts": {"create": len(creates), "delete": len(deletes),
                   "replace": len({x["path"] for x in creates} & {x["path"] for x in deletes}),
                   "batches": len(batches)},
        "batches": batches,
        "safety": {"drive_mutation": False, "git_commit": False, "push": False,
                   "build_deploy": False, "target_secret_scan": "PASSED"}
    }
    pathlib.Path("rollback_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary = [
        "# Drive rollback plan (PREVIEW ONLY)", "",
        "- Request ID: " + plan["request_id"], "- Current main: " + head, "- Target commit: " + target,
        "- Live Drive inventory: " + str(len(current_drive)) + " managed files",
        "- Drive fingerprint: " + drive_fingerprint, "- Target Commit Secret Scan: PASSED",
        "- CREATE: " + str(len(creates)), "- DELETE: " + str(len(deletes)),
        "- REPLACE: " + str(plan["counts"]["replace"]), "- Batches: " + str(len(batches)), "",
        "The plan compares live Drive bytes directly with target Commit manifest/blob bytes.",
        "No Drive mutation, Git commit, Push, Build, or Deploy was performed.",
        "The service Actions dispatch each batch directly to Master Drive Manager; review its callback, then edit this same service Issue to approve APPLY."
    ]
    pathlib.Path("rollback_summary.md").write_text("\n".join(summary) + "\n", encoding="utf-8")
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(summary) + "\n")
    print("ROLLBACK_PLAN_READY=true", "CURRENT_HEAD", head, "TARGET_COMMIT", target,
          "DRIVE_FILES", len(current_drive), "DRIVE_FINGERPRINT", drive_fingerprint,
          "CREATE", len(creates), "DELETE", len(deletes), "BATCHES", len(batches),
          "TARGET_SECRET_SCAN=PASSED", "DRIVE_MUTATION=false", sep="\n")


if __name__ == "__main__":
    try: main()
    except SystemExit: raise
    except Exception as exc:
        print("ERROR: Unexpected rollback planner failure: "+type(exc).__name__,file=sys.stderr)
        raise SystemExit(1)