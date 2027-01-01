#!/usr/bin/env python3
"""Deterministic incremental Google Drive -> GitHub sync engine (V2)."""
from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zipfile

# Tests and tools load this file by absolute path; make sibling modules resolvable.
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import undo_redo_core

API = "https://www.googleapis.com/drive/v3/files"
SCHEMA_VERSION = 2
MANIFEST_PATH = os.environ.get("DRIVE_SYNC_MANIFEST_PATH", ".drive-sync-manifest.json")
OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", os.environ.get("GITHUB_REPOSITORY", "local/test").split("/", 1)[0])
DEFAULT_EXCLUDED_DIRS = {
    ".git", ".github", ".venv", "venv", "env", "__pycache__", "logs",
    "backup_history", "old_backup", "backup", "build", "dist",
    "node_modules", "log_data", ".vscode", ".idea"
}
DEFAULT_EXCLUDED_PATTERNS = [
    ".env", ".env.*", "*credentials*.json", "*service-account*.json",
    "*service_account*.json", "*.pem", "*.key", "*.p12", "*.pfx", "*.p8",
    "config.yaml", "*.swp", "*.swo", "*.tmp", "*.bak", "*.log", "*~",
    ".ds_store", "thumbs.db", "*.xlsx", "*.xls", "*.ods", "*.csv",
    "*.doc", "*.docx", "*.pdf", "*.ppt", "*.pptx", "*.zip", "*.tar",
    "*.gz", "*.7z"
]


def get_exclusions(env=None):
    if env is None:
        env = dict(os.environ)
        config_path = pathlib.Path(env.get("UNDO_REDO_CONFIG", ".github/undo-redo-config.json"))
        if config_path.exists():
            config = json.loads(config_path.read_text(encoding="utf-8"))
            overrides = config.get("sync_exclusions", {})
            allowed = {"EXCLUDE_CONFIG_YAML", "EXCLUDE_LOG_DATA"}
            if not isinstance(overrides, dict) or set(overrides) - allowed or any(type(v) is not bool for v in overrides.values()):
                raise SystemExit("ERROR: Invalid service sync_exclusions policy.")
            env.update({key: str(value).lower() for key, value in overrides.items()})
    dirs = set(DEFAULT_EXCLUDED_DIRS)
    patterns = list(DEFAULT_EXCLUDED_PATTERNS)
    if str(env.get("EXCLUDE_LOG_DATA", "true")).strip().lower() in ("false", "0", "no"):
        dirs.discard("log_data")
    if str(env.get("EXCLUDE_CONFIG_YAML", "true")).strip().lower() in ("false", "0", "no"):
        patterns = [pattern for pattern in patterns if pattern != "config.yaml"]
    return dirs, patterns


EXCLUDED_DIRS, EXCLUDED_PATTERNS = get_exclusions()
TEXT_EXTENSIONS = {
    ".py", ".sh", ".bash", ".html", ".htm", ".css", ".js", ".mjs",
    ".cjs", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".conf",
    ".txt", ".md", ".xml", ".sql", ".properties", ".env"
}
SIGNATURES = [
    ("private-key", re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("github-token", re.compile(rb"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("google-api-key", re.compile(rb"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("google-oauth-secret", re.compile(rb"\bGOCSPX-[A-Za-z0-9_-]{20,}\b")),
    ("aws-access-key", re.compile(rb"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(rb"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("telegram-bot-token", re.compile(rb"\b[0-9]{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("stripe-live-key", re.compile(rb"\b(?:sk|rk)_live_[A-Za-z0-9]{16,}\b")),
    ("jwt", re.compile(rb"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("bearer-token", re.compile(rb"(?i)\bBearer\s+[A-Za-z0-9._~-]{24,}")),
    ("database-uri", re.compile(rb"(?i)\b(?:postgres|mysql|mongodb)(?:\+srv)?://[^:/\s]+:[^@\s/]+@"))
]
ASSIGNMENT = re.compile(
    rb"""(?i)\b(api[_-]?key|client[_-]?secret|secret[_-]?key|access[_-]?token|refresh[_-]?token|password|passwd)\b\s*[:=]\s*(['"])([^'"\r\n]{8,})\2"""
)
PLACEHOLDERS = (b"$", b"your_", b"example", b"placeholder", b"changeme", b"replace_me", b"xxxxx", b"none", b"null")

ROOT_ID = os.environ.get("DRIVE_FOLDER_ID", "")
TOKEN = os.environ.get("ACCESS_TOKEN", "")
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")


def get_control_config(env=None):
    env = os.environ if env is None else env
    issue_number = int(env.get("CONTROL_ISSUE_NUMBER", "1"))
    workflow_path = env.get("CONTROL_WORKFLOW_PATH", ".github/workflows/drive-sync.yml")
    return issue_number, workflow_path


CONTROL_ISSUE_NUMBER, CONTROL_WORKFLOW_PATH = get_control_config()
SUMMARY = pathlib.Path(os.environ.get("GITHUB_STEP_SUMMARY", "/tmp/drive-sync-v2-summary.md"))


def fail(message: str) -> None:
    print("ERROR: " + message, file=sys.stderr)
    raise SystemExit(1)


def truth(value) -> bool:
    return str(value or "").strip().lower() in ("true", "1", "yes")


def safe_path(value: str) -> bool:
    if not isinstance(value, str) or not value or "\\" in value:
        return False
    parts = value.split("/")
    return (
        not value.startswith("/")
        and all(part not in ("", ".", "..", ".git", ".github") for part in parts)
        and value != MANIFEST_PATH
        and not any(ord(ch) < 32 for ch in value)
    )


def parse_paths(value: str) -> list[str]:
    if not value.strip():
        return []
    items = [x.strip() for x in value.split(";") if x.strip()]
    if len(items) != len(set(items)) or any(not safe_path(x) for x in items):
        fail("Approved paths contain duplicates or unsafe paths.")
    return sorted(items)


def parse_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for raw in body.splitlines():
        line = raw.strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", key):
            if key in fields:
                fail("Duplicate control field: " + key)
            fields[key] = value.strip()
    return fields


def get_control() -> tuple[str, dict[str, str]]:
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    if os.environ.get("GITHUB_ACTOR") != OWNER:
        fail("Only the repository owner may start this workflow.")
    if event_name == "issues":
        event = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
        issue = event.get("issue", {})
        if issue.get("number") != CONTROL_ISSUE_NUMBER or issue.get("pull_request"):
            fail("Only the configured owner control issue is accepted.")
        if event.get("sender", {}).get("login") != OWNER:
            fail("Issue edit actor is not the repository owner.")
        fields = parse_fields(issue.get("body") or "")
    elif event_name == "workflow_dispatch":
        fields = {
            "DRIVE_SYNC_COMMAND": os.environ.get("INPUT_COMMAND", "PREVIEW"),
            "REQUEST_ID": os.environ.get("INPUT_REQUEST_ID", ""),
            "EXPECTED_HEAD": os.environ.get("INPUT_EXPECTED_HEAD", ""),
            "PREVIEW_RUN_ID": os.environ.get("INPUT_PREVIEW_RUN_ID", ""),
            "APPROVED_ADD": os.environ.get("INPUT_APPROVED_ADD", ""),
            "APPROVED_MODIFY": os.environ.get("INPUT_APPROVED_MODIFY", ""),
            "APPROVED_DELETE": os.environ.get("INPUT_APPROVED_DELETE", ""),
            "APPROVED_MANIFEST": os.environ.get("INPUT_APPROVED_MANIFEST", "false"),
            "CONFIRM_PUSH": os.environ.get("INPUT_CONFIRM_PUSH", "false")
        }
    else:
        fail("Unsupported trigger event: " + event_name)
    mode = fields.get("DRIVE_SYNC_COMMAND", "").upper()
    if mode not in ("PREVIEW", "SYNC"):
        fail("Set DRIVE_SYNC_COMMAND=PREVIEW or SYNC.")
    return mode, fields


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], check=False, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    if result.returncode != 0:
        fail("Git command failed: git " + " ".join(args) + "\n" + result.stdout)
    return result.stdout.strip()


class StripCrossHostAuthRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlsplit(req.full_url).netloc != urllib.parse.urlsplit(newurl).netloc:
            redirected.remove_header("Authorization")
        return redirected


OPENER = urllib.request.build_opener(StripCrossHostAuthRedirect())


def request_bytes(url: str, headers: dict[str, str], timeout: int = 60) -> bytes:
    last_error = None
    for attempt in range(4):
        request = urllib.request.Request(url, headers=headers)
        try:
            with OPENER.open(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            if attempt == 3:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError(str(last_error))


def drive_json(params: dict[str, str]) -> dict:
    url = API + "?" + urllib.parse.urlencode(params)
    data = request_bytes(url, {"Authorization": "Bearer " + TOKEN})
    return json.loads(data.decode("utf-8"))


def list_children(folder_id: str):
    page = None
    while True:
        params = {
            "q": "'" + folder_id + "' in parents and trashed=false",
            "pageSize": "1000",
            "fields": "nextPageToken,files(id,name,mimeType,size,md5Checksum,modifiedTime,version)"
        }
        if page:
            params["pageToken"] = page
        data = drive_json(params)
        yield from data.get("files", [])
        page = data.get("nextPageToken")
        if not page:
            break


def collect_files() -> dict[str, dict]:
    found: dict[str, dict] = {}

    def walk(folder_id: str, prefix: str = ""):
        for item in list_children(folder_id):
            name = item.get("name", "")
            mime = item.get("mimeType", "")
            if not name or name in (".", "..") or "/" in name or "\\" in name:
                fail("Unsafe Drive filename encountered.")
            if mime == "application/vnd.google-apps.folder":
                if name.lower() not in EXCLUDED_DIRS:
                    walk(item["id"], (prefix + "/" if prefix else "") + name)
                continue
            if mime.startswith("application/vnd.google-apps."):
                continue
            if any(fnmatch.fnmatchcase(name.lower(), pattern) for pattern in EXCLUDED_PATTERNS):
                continue
            path = (prefix + "/" if prefix else "") + name
            if not safe_path(path):
                fail("Unsafe or reserved Drive path encountered: " + path)
            if path in found:
                fail("Duplicate Drive path encountered: " + path)
            found[path] = {
                "id": str(item["id"]),
                "mime_type": mime or "application/octet-stream",
                "size": int(item["size"]) if item.get("size") is not None else None,
                "md5_checksum": item.get("md5Checksum"),
                "modified_time": item.get("modifiedTime"),
                "version": str(item.get("version")) if item.get("version") is not None else None
            }

    walk(ROOT_ID)
    return found


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def md5_file(path: pathlib.Path) -> str:
    digest = hashlib.md5(usedforsecurity=False)
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def local_file(path: str) -> pathlib.Path:
    target = pathlib.Path(path)
    if target.is_symlink():
        fail("Managed path is a symlink; refusing to follow it: " + path)
    return target


def download_file(path: str, meta: dict) -> bytes:
    url = API + "/" + urllib.parse.quote(meta["id"], safe="") + "?alt=media"
    data = request_bytes(url, {"Authorization": "Bearer " + TOKEN}, timeout=120)
    expected_size = meta.get("size")
    if expected_size is not None and len(data) != expected_size:
        fail("Downloaded size does not match Drive metadata: " + path)
    expected_md5 = meta.get("md5_checksum")
    if expected_md5 and hashlib.md5(data, usedforsecurity=False).hexdigest() != expected_md5:
        fail("Downloaded MD5 does not match Drive metadata: " + path)
    target = local_file(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".drive-sync-v2-part")
    temp.write_bytes(data)
    temp.chmod(0o755 if target.suffix.lower() == ".sh" else 0o644)
    temp.replace(target)
    return data


def load_manifest(path: pathlib.Path) -> tuple[int, dict[str, dict]]:
    if not path.is_file():
        fail("Existing sync manifest is missing.")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail("Existing sync manifest is unreadable: " + str(exc))
    if not isinstance(raw, dict) or not isinstance(raw.get("files"), (list, dict)):
        fail("Invalid sync manifest schema.")
    if isinstance(raw["files"], list):
        old = {}
        for name in raw["files"]:
            if not safe_path(name) or name in old:
                fail("Unsafe or duplicate path in V1 manifest.")
            old[name] = {}
        return 1, old
    old = raw["files"]
    if raw.get("schema_version") != SCHEMA_VERSION:
        fail("Unsupported manifest schema version.")
    for name, record in old.items():
        if not safe_path(name) or not isinstance(record, dict):
            fail("Unsafe path or invalid record in V2 manifest.")
        if not re.fullmatch(r"[0-9a-f]{64}", str(record.get("sha256", ""))):
            fail("V2 manifest record is missing a valid SHA-256: " + name)
    return SCHEMA_VERSION, old


def record_for(meta: dict, sha256: str) -> dict:
    record = {
        "drive_file_id": meta["id"],
        "mime_type": meta.get("mime_type"),
        "size": meta.get("size"),
        "md5_checksum": meta.get("md5_checksum"),
        "sha256": sha256
    }
    if not meta.get("md5_checksum"):
        record["modified_time"] = meta.get("modified_time")
        record["version"] = meta.get("version")
    return record


def should_download(meta: dict, previous: dict | None, schema: int, target: pathlib.Path, was_managed: bool) -> bool:
    if target.is_symlink():
        fail("Managed path is a symlink: " + str(target))
    if not target.is_file():
        if was_managed:
            fail("A previously managed GitHub file is missing locally: " + str(target))
        return True
    local_size = target.stat().st_size
    local_sha = sha256_file(target)
    drive_size = meta.get("size")
    drive_md5 = meta.get("md5_checksum")

    if schema == SCHEMA_VERSION and previous:
        if local_sha != previous.get("sha256"):
            fail("GitHub file drifted from the last V2 manifest; reconcile before syncing: " + str(target))
        old_md5 = previous.get("md5_checksum")
        old_size = previous.get("size")
        if drive_md5 and old_md5 and drive_md5 == old_md5 and drive_size == old_size:
            return False
        if drive_md5 and not old_md5 and drive_size == local_size and md5_file(target) == drive_md5:
            return False
        if not drive_md5 and not old_md5:
            if not meta.get("version") and not meta.get("modified_time"):
                return True
            same_metadata = (
                meta.get("id") == previous.get("drive_file_id")
                and drive_size == old_size
                and meta.get("version") == previous.get("version")
                and meta.get("modified_time") == previous.get("modified_time")
            )
            return not same_metadata
        return True

    # V1 bootstrap: use Drive's MD5 to verify against the already checked-out Git file.
    # Only files that cannot be proven identical are downloaded.
    if drive_md5 and drive_size == local_size and md5_file(target) == drive_md5:
        return False
    return True


def ignored_paths(paths):
    """Check exact paths against the current .gitignore in one Git process."""
    if not paths:
        return set()
    data = b"".join(path.encode("utf-8") + bytes(1) for path in sorted(paths))
    result = subprocess.run(["git","check-ignore","--no-index","--stdin","-z"],
                            input=data,stdout=subprocess.PIPE,check=False)
    if result.returncode not in (0,1):
        fail("git check-ignore failed")
    ignored = {item.decode("utf-8") for item in result.stdout.split(bytes(1)) if item}
    if not ignored.issubset(paths) or bool(ignored) != (result.returncode == 0):
        fail("Inconsistent git check-ignore output")
    return ignored


def changed_paths(paths):
    if not paths:
        return set()
    raw = subprocess.check_output(["git","diff","--no-ext-diff","--no-renames",
                                   "--name-only","-z","HEAD","--"])
    names = set(raw.split(bytes(1)))
    return {path for path in paths if path.encode("utf-8") in names}


def scan_secrets(paths: list[str]) -> None:
    findings = []
    for name in paths:
        path = local_file(name)
        if not path.is_file():
            fail("Managed file is missing before Secret scan: " + name)
        data = path.read_bytes()
        for label, pattern in SIGNATURES:
            if pattern.search(data):
                findings.append((name, 0, label))
        if path.suffix.lower() in TEXT_EXTENSIONS or path.name in {"Dockerfile", ".gitignore", ".dockerignore", ".gcloudignore"}:
            for line_number, line in enumerate(data.splitlines(), 1):
                match = ASSIGNMENT.search(line)
                if match:
                    value = match.group(3).strip().lower()
                    if not any(marker in value for marker in PLACEHOLDERS):
                        findings.append((name, line_number, "literal-secret-assignment"))
    if findings:
        print("Potential secrets detected; values are not printed:")
        for name, line, label in findings:
            print(name + (":" + str(line) if line else "") + " [" + label + "]")
        fail("Secret scan failed. No Git changes were staged or pushed.")
    print("SECRET_SCAN=PASSED")


def content_fingerprint(records: dict[str, dict]) -> str:
    canonical = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(canonical)


def github_json(url: str) -> dict:
    data = request_bytes(url, {
        "Authorization": "Bearer " + GITHUB_TOKEN,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28"
    }, timeout=120)
    return json.loads(data.decode("utf-8"))


def verify_preview_artifact(fields: dict, expected_head: str, added: list[str], modified: list[str], deleted: list[str], manifest_changed: bool, fingerprint: str) -> None:
    run_id = fields.get("PREVIEW_RUN_ID", "").strip()
    request_id = fields.get("REQUEST_ID", "").strip()
    if not re.fullmatch(r"[0-9]{5,20}", run_id):
        fail("SYNC requires the real successful PREVIEW_RUN_ID.")
    base = "https://api.github.com/repos/" + GITHUB_REPOSITORY
    run = github_json(base + "/actions/runs/" + run_id)
    if (
        run.get("status") != "completed" or run.get("conclusion") != "success"
        or run.get("head_branch") != "main" or run.get("head_sha") != expected_head
        or run.get("event") not in ("issues", "workflow_dispatch")
        or run.get("actor", {}).get("login") != "dreamer7607"
        or run.get("path") != CONTROL_WORKFLOW_PATH
        or run.get("name") != "Drive to GitHub Sync"
    ):
        fail("PREVIEW_RUN_ID is not a successful owner-run of this workflow on the approved main SHA.")
    artifact_name = "drive-sync-v2-preview-" + request_id
    artifacts = github_json(base + "/actions/runs/" + run_id + "/artifacts").get("artifacts", [])
    artifact = next((item for item in artifacts if item.get("name") == artifact_name and not item.get("expired")), None)
    if not artifact or not artifact.get("archive_download_url"):
        fail("The exact PREVIEW snapshot artifact is missing or expired.")
    archive = request_bytes(artifact["archive_download_url"], {
        "Authorization": "Bearer " + GITHUB_TOKEN,
        "Accept": "application/vnd.github+json"
    }, timeout=120)
    try:
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            names = [name for name in bundle.namelist() if name == "preview.json" or name.endswith("/preview.json")]
            if len(names) != 1:
                fail("PREVIEW artifact must contain exactly one preview.json.")
            snapshot = json.loads(bundle.read(names[0]).decode("utf-8"))
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, json.JSONDecodeError):
        fail("PREVIEW artifact is invalid or unreadable.")
    expected = {
        "schema_version": SCHEMA_VERSION,
        "mode": "PREVIEW",
        "request_id": request_id,
        "run_id": int(run_id),
        "repository": GITHUB_REPOSITORY,
        "branch": "main",
        "base_head": expected_head,
        "added": added,
        "modified": modified,
        "deleted": deleted,
        "manifest_changed": manifest_changed,
        "content_fingerprint": fingerprint
    }
    for key, value in expected.items():
        if snapshot.get(key) != value:
            fail("Current Drive state no longer matches the approved PREVIEW (" + key + "). Run PREVIEW again.")


def set_step_output(name: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as output:
            output.write(name + "=" + str(value) + "\n")


def validate_push_approval(fields: dict) -> None:
    """Require an explicit Push approval independently of the exact change lists."""
    if not truth(fields.get("CONFIRM_PUSH")):
        fail("SYNC requires CONFIRM_PUSH=true.")


def validate_approved_changes(fields: dict, added: list[str], modified: list[str], deleted: list[str], manifest_changed: bool) -> None:
    """Treat the exact PREVIEW-matching A/M/D lists as approval; Push remains separate."""
    if parse_paths(fields.get("APPROVED_ADD", "")) != added:
        fail("APPROVED_ADD does not exactly match PREVIEW.")
    if parse_paths(fields.get("APPROVED_MODIFY", "")) != modified:
        fail("APPROVED_MODIFY does not exactly match PREVIEW.")
    if parse_paths(fields.get("APPROVED_DELETE", "")) != deleted:
        fail("APPROVED_DELETE does not exactly match PREVIEW.")
    if truth(fields.get("APPROVED_MANIFEST")) != manifest_changed:
        fail("APPROVED_MANIFEST must exactly match the PREVIEW manifest_changed value.")


def preview_handoff(snapshot):
    """Render the exact payload for an owner-approved control issue save."""
    import unicodedata
    if (snapshot["schema_version"] != 2 or snapshot["mode"] != "PREVIEW"
            or snapshot["branch"] != "main" or snapshot["repository"] != GITHUB_REPOSITORY
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", GITHUB_REPOSITORY)
            or not re.fullmatch(r"[0-9a-f]{40}", snapshot["base_head"])
            or not re.fullmatch(r"[0-9]{5,20}", str(snapshot["run_id"]))
            or str(uuid.UUID(snapshot["request_id"])) != snapshot["request_id"]
            or type(snapshot["manifest_changed"]) is not bool):
        raise ValueError("Invalid PREVIEW identity")
    groups = [snapshot[k] for k in ("added","modified","deleted")]
    seen = set()
    for group in groups:
        if not isinstance(group, list) or group != sorted(group):
            raise ValueError("Invalid PREVIEW group")
        for path in group:
            if (not safe_path(path) or path != path.strip() or ";" in path or path in seen
                    or any(unicodedata.category(c) in {"Cc","Cf","Zl","Zp"} for c in path)):
                raise ValueError("Path cannot be represented safely in the approval field")
            seen.add(path)
    if not seen and not snapshot["manifest_changed"]:
        return ""
    fields = dict(DRIVE_SYNC_COMMAND="SYNC", REQUEST_ID=snapshot["request_id"],
                  EXPECTED_HEAD=snapshot["base_head"], PREVIEW_RUN_ID=str(snapshot["run_id"]),
                  APPROVED_ADD=";".join(groups[0]), APPROVED_MODIFY=";".join(groups[1]),
                  APPROVED_DELETE=";".join(groups[2]),
                  APPROVED_MANIFEST=str(snapshot["manifest_changed"]).lower(), CONFIRM_PUSH="true")
    body = "\n".join(k+"="+v for k,v in fields.items())
    if len(body.encode("utf-8")) > 60000 or parse_fields(body) != fields:
        raise ValueError("Approval draft cannot round trip")
    validate_approved_changes(parse_fields(body), *groups, snapshot["manifest_changed"])
    return body


def show_handoff(snapshot):
    draft = preview_handoff(snapshot)
    with SUMMARY.open("a",encoding="utf-8") as out:
        if not draft:
            out.write("\n### 변경 없음 · Push 생략\n")
            return
        out.write("\n### 변경 검토 및 Push 승인 대기\n")
        out.write("실행 성공을 확인한 뒤 추가·수정·삭제 전체 목록을 검토하세요. ")
        if snapshot["deleted"]:
            out.write("삭제 목록에 별도 동의한 경우에만 진행하세요. ")
        out.write("main Push는 자동 배포를 시작할 수 있습니다.\n\n")
        out.write(f"[제어 이슈 열기](https://github.com/{GITHUB_REPOSITORY}/issues/{CONTROL_ISSUE_NUMBER})")
        out.write(" → Edit → 아래 본문 전체 붙여넣기 → 목록을 검토하고 Push 및 자동 배포를 승인할 때만 저장\n\n")
        out.write("```text\n"+draft+"\n```\n")


def main() -> None:
    if not ROOT_ID or not TOKEN:
        fail("DRIVE_FOLDER_ID and ACCESS_TOKEN are required.")
    mode, fields = get_control()
    request_id = fields.get("REQUEST_ID", "").strip()
    if mode == "PREVIEW" and not request_id:
        request_id = str(uuid.uuid4())
    if request_id:
        try:
            uuid.UUID(request_id)
        except ValueError:
            fail("REQUEST_ID must be a UUID.")
    fields["REQUEST_ID"] = request_id
    set_step_output("mode", mode)
    set_step_output("request_id", request_id)

    expected_head = fields.get("EXPECTED_HEAD", "").strip().lower()
    if mode == "SYNC":
        if not request_id or not re.fullmatch(r"[0-9a-f]{40}", expected_head):
            fail("SYNC requires REQUEST_ID and exact EXPECTED_HEAD.")
        if not re.fullmatch(r"[0-9]{5,20}", fields.get("PREVIEW_RUN_ID", "").strip()):
            fail("SYNC requires PREVIEW_RUN_ID.")
        validate_push_approval(fields)

    if git("status", "--porcelain"):
        fail("Checkout is not clean; refusing sync.")
    base_head = git("rev-parse", "HEAD")
    if mode == "SYNC" and base_head != expected_head:
        fail("main HEAD changed since PREVIEW. Run PREVIEW again; no Push.")

    found = collect_files()
    schema, old_records = load_manifest(pathlib.Path(MANIFEST_PATH))
    old_paths = set(old_records)

    # Use the Drive-managed .gitignore when present; otherwise retain the checked-out
    # repository .gitignore (some services intentionally do not store it in Drive).
    gitignore_meta = found.get(".gitignore")
    gitignore_previous = old_records.get(".gitignore")
    gitignore_target = local_file(".gitignore")
    gitignore_existed_before = gitignore_target.is_file()
    gitignore_download = False
    gitignore_sha = None
    eligible = {}
    if gitignore_meta is not None:
        gitignore_download = should_download(gitignore_meta, gitignore_previous, schema, gitignore_target, ".gitignore" in old_paths)
        if gitignore_download:
            download_file(".gitignore", gitignore_meta)
            print("DOWNLOADED .gitignore")
        gitignore_sha = sha256_file(gitignore_target)
        eligible[".gitignore"] = gitignore_meta

    ignored = ignored_paths(set(found) - {".gitignore"})
    for name, meta in found.items():
        if name == ".gitignore" or name in ignored:
            continue
        eligible[name] = meta

    current_paths = set(eligible)
    deleted = sorted(old_paths - current_paths)
    added: list[str] = []
    modified: list[str] = []
    candidate_records: dict[str, dict] = {}
    downloaded: list[str] = []

    for name in sorted(current_paths):
        meta = eligible[name]
        previous = old_records.get(name)
        target = local_file(name)
        was_managed = name in old_paths
        if name == ".gitignore":
            sha = gitignore_sha
            if not was_managed:
                if gitignore_existed_before:
                    fail("Unmanaged GitHub path conflicts with new Drive path: " + name)
                added.append(name)
        else:
            if not was_managed and target.exists():
                fail("Unmanaged GitHub path conflicts with new Drive path: " + name)
            needs_download = should_download(meta, previous, schema, target, was_managed)
            before_sha = sha256_file(target) if target.is_file() else None
            if needs_download:
                data = download_file(name, meta)
                downloaded.append(name)
                print("DOWNLOADED", name)
                sha = sha256_bytes(data)
            else:
                sha = sha256_file(target)
            if not was_managed:
                tracked = subprocess.run(["git", "ls-files", "--error-unmatch", "--", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if tracked.returncode == 0:
                    fail("GitHub contains an unmanaged path that conflicts with Drive: " + name)
                added.append(name)
            elif before_sha is not None and sha != before_sha:
                modified.append(name)
        candidate_records[name] = record_for(meta, sha)

    # Include .gitignore in the manifest only when it is part of the Drive-managed set.
    if gitignore_meta is not None:
        candidate_records[".gitignore"] = record_for(gitignore_meta, gitignore_sha)

    # Scan all managed files plus a checked-out .gitignore used for path filtering.
    scan_paths = set(current_paths)
    if gitignore_target.is_file():
        scan_paths.add(".gitignore")
    scan_secrets(sorted(scan_paths))

    manifest_payload = {"schema_version": SCHEMA_VERSION, "files": candidate_records}
    manifest_text = json.dumps(manifest_payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    manifest_path = pathlib.Path(MANIFEST_PATH)
    manifest_changed = manifest_path.read_text(encoding="utf-8") != manifest_text
    fingerprint = content_fingerprint(candidate_records)
    state_fingerprint = undo_redo_core.fingerprint_records(candidate_records)
    set_step_output("state_fingerprint", state_fingerprint)

    # Use Git's view as the final authority for content changes.
    added = sorted(set(added))
    modified = sorted(set(modified) - set(added))
    deleted = sorted(deleted)
    modified = sorted(set(modified) | changed_paths(current_paths - set(added)))

    print("BASE_HEAD", base_head)
    print("CONTENT_FINGERPRINT", fingerprint)
    print("MANIFEST_SCHEMA", SCHEMA_VERSION)
    print("ELIGIBLE_FILES", len(current_paths))
    print("DOWNLOADED_FILES", len(downloaded) + (1 if gitignore_download else 0))
    print("ADDED_FILES", len(added))
    print("MODIFIED_FILES", len(modified))
    print("DELETED_FILES", len(deleted))
    for name in added:
        print("A", name)
    for name in modified:
        print("M", name)
    for name in deleted:
        print("D", name)
    if manifest_changed:
        print("M .drive-sync-manifest.json")

    summary = [
        "# Drive to GitHub " + mode + " (V2)", "",
        "Base main SHA: " + base_head,
        "Eligible files: " + str(len(current_paths)),
        "Downloaded files: " + str(len(downloaded) + (1 if gitignore_download else 0)),
        "Secret scan: PASSED", "Content fingerprint: " + fingerprint, "",
        "## Exact changes"
    ]
    for label, paths in (("A", added), ("M", modified), ("D", deleted)):
        if paths:
            summary.append("### " + label)
            summary.extend("- " + name for name in paths)
    if manifest_changed:
        summary.append("- M .drive-sync-manifest.json (V2 metadata manifest)")
    if not added and not modified and not deleted and not manifest_changed:
        summary.append("No changes.")
    if mode == "PREVIEW":
        summary.extend(["", "PREVIEW_ONLY: no commit and no push."])
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    with SUMMARY.open("a", encoding="utf-8") as output:
        output.write("\n".join(summary) + "\n")

    if mode == "PREVIEW":
        snapshot = {
            "schema_version": SCHEMA_VERSION,
            "mode": "PREVIEW",
            "request_id": request_id,
            "run_id": int(os.environ["GITHUB_RUN_ID"]),
            "repository": GITHUB_REPOSITORY,
            "branch": "main",
            "base_head": base_head,
            "eligible_files": len(current_paths),
            "downloaded_files": len(downloaded) + (1 if gitignore_download else 0),
            "added": added,
            "modified": modified,
            "deleted": deleted,
            "manifest_changed": manifest_changed,
            "content_fingerprint": fingerprint
        }
        pathlib.Path("preview.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        show_handoff(snapshot)
        print("PREVIEW_ONLY=true")
        print("NO_COMMIT_NO_PUSH=true")
        return

    verify_preview_artifact(fields, expected_head, added, modified, deleted, manifest_changed, fingerprint)
    validate_approved_changes(fields, added, modified, deleted, manifest_changed)

    for name in deleted:
        target = local_file(name)
        if target.is_file():
            target.unlink()
        elif target.exists():
            fail("Managed deleted path is not a file: " + name)

    manifest_path.write_text(manifest_text, encoding="utf-8")
    approved_paths = sorted(set(added) | set(modified) | set(deleted))
    if approved_paths:
        subprocess.run(["git", "add", "-A", "--", *[":(literal)" + name for name in approved_paths]], check=True)
    if manifest_changed:
        subprocess.run(["git", "add", "-f", "--", ":(literal).drive-sync-manifest.json"], check=True)

    staged_raw = subprocess.check_output(["git", "diff", "--cached", "--name-only", "-z"])
    staged = {name for name in staged_raw.decode("utf-8").split("\0") if name}
    expected_staged = set(approved_paths)
    if manifest_changed:
        expected_staged.add(MANIFEST_PATH)
    if staged != expected_staged:
        fail("Staged paths do not exactly match the approved PREVIEW.")
    if subprocess.run(["git", "diff", "--cached", "--check"]).returncode != 0:
        fail("Staged diff check failed.")
    if not staged:
        print("No changes. Commit/Push skipped.")
        return

    subprocess.run([sys.executable, ".github/scripts/undo_redo.py", "pre-sync", state_fingerprint], check=True)

    git("fetch", "origin", "main")
    if git("rev-parse", "origin/main") != expected_head:
        fail("origin/main changed during SYNC. Push aborted.")
    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(["git", "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], check=True)
    subprocess.run(["git", "diff", "--cached", "--name-status"], check=True)
    subprocess.run(["git", "commit", "-m", "Sync approved Google Drive changes"], check=True)
    subprocess.run(["git", "push", "origin", "HEAD:main"], check=True)
    pushed = git("rev-parse", "HEAD")
    set_step_output("pushed_commit", pushed)
    print("PUSHED_COMMIT", pushed)
    if git("status", "--porcelain"):
        fail("Working tree is not clean after Push.")


if __name__ == "__main__":
    main()
