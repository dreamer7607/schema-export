"""Pure Git tree, manifest, secret-scan, diff, and MDM batch helpers."""
import base64, fnmatch, hashlib, importlib.util, json, mimetypes, os, pathlib, re, subprocess, sys

REPO = os.environ.get("GITHUB_REPOSITORY", "local/test")
OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", REPO.split("/", 1)[0])
MANIFEST = os.environ.get("DRIVE_SYNC_MANIFEST_PATH", ".drive-sync-manifest.json")
MAX_PATHS, MAX_FILE, MAX_BATCH, MAX_ISSUE = 10, 2 * 1024 * 1024, 5 * 1024 * 1024, 50000

def fail(message):
    print("ERROR: " + message, file=sys.stderr)
    raise SystemExit(1)


def git(*args, binary=False):
    r = subprocess.run(["git", *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=not binary)
    if r.returncode:
        err = r.stderr if not binary else r.stderr.decode("utf-8", "replace")
        fail("Git command failed: git " + " ".join(args) + "\n" + err.strip())
    return r.stdout


def safe_path(path):
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    parts = path.split("/")
    return path != MANIFEST and all(x not in ("", ".", "..", ".git", ".github") for x in parts) and not any(ord(c) < 32 for c in path)


def parse_paths(value):
    paths = sorted(x.strip() for x in value.split(";") if x.strip())
    if len(paths) != len(set(paths)) or any(not safe_path(x) for x in paths):
        fail("Required path list contains duplicates or unsafe paths.")
    return paths


def load_engine():
    spec = importlib.util.spec_from_file_location("drive_sync_v2", ".github/scripts/drive_sync_v2.py")
    if not spec or not spec.loader:
        fail("Could not load Drive Sync V2.")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def tree(commit):
    raw = git("ls-tree", "-r", "-z", "--full-tree", commit, binary=True)
    out = {}
    for rec in raw.split(b"\0"):
        if not rec:
            continue
        try:
            hdr, raw_path = rec.split(b"\t", 1)
            mode, typ, oid = hdr.decode("ascii").split(" ")
            path = raw_path.decode("utf-8")
        except Exception:
            fail("Unsupported Git tree entry.")
        if typ != "blob" or not safe_path(path):
            continue
        if mode not in ("100644", "100755"):
            fail("Non-regular Git file is not supported: " + path)
        if path in out:
            fail("Duplicate Git tree path: " + path)
        out[path] = oid
    return out


def tree_paths(commit):
    raw = git("ls-tree", "-r", "-z", "--full-tree", commit, binary=True)
    return {r.split(b"\t", 1)[1].decode("utf-8") for r in raw.split(b"\0") if r and b"\t" in r}


def read_manifest(commit, paths, entries, engine):
    if MANIFEST not in paths:
        fail("V2 Drive Sync manifest is missing at " + commit[:12] + ".")
    try:
        m = json.loads(git("show", commit + ":" + MANIFEST, binary=True).decode("utf-8"))
    except Exception:
        fail("V2 Drive Sync manifest is invalid at " + commit[:12] + ".")
    if not isinstance(m, dict) or m.get("schema_version") != 2 or not isinstance(m.get("files"), dict):
        fail("Rollback requires a valid V2 Drive Sync manifest.")
    records = m["files"]
    for p, rec in records.items():
        if not safe_path(p) or p not in entries or not isinstance(rec, dict) or not re.fullmatch(r"[0-9a-f]{64}", str(rec.get("sha256", ""))):
            fail("Unsafe or invalid manifest entry: " + str(p))
        if not engine.safe_path(p) or any(x.lower() in engine.EXCLUDED_DIRS for x in p.split("/")[:-1]) or any(fnmatch.fnmatchcase(p.split("/")[-1].lower(), pat) for pat in engine.EXCLUDED_PATTERNS):
            fail("Manifest contains an excluded/unmanaged path: " + p)
    return records


def files_for(commit, entries, records):
    result = {}
    for path, rec in sorted(records.items()):
        data = git("cat-file", "blob", entries[path], binary=True)
        digest = hashlib.sha256(data).hexdigest()
        if digest != rec["sha256"] or (rec.get("size") is not None and int(rec["size"]) != len(data)):
            fail("Git blob does not match manifest SHA/size: " + path)
        result[path] = {"sha256": digest, "size": len(data),
                        "mime_type": str(rec.get("mime_type") or mimetypes.guess_type(path)[0] or "application/octet-stream"),
                        "bytes": data}
    return result


def secret_scan(files, engine):
    found = []
    for path, item in files.items():
        data = item["bytes"]
        for label, pattern in engine.SIGNATURES:
            if pattern.search(data):
                found.append((path, label))
        name = pathlib.PurePosixPath(path).name
        if pathlib.PurePosixPath(path).suffix.lower() in engine.TEXT_EXTENSIONS or name in {"Dockerfile", ".gitignore", ".dockerignore", ".gcloudignore"}:
            for line in data.splitlines():
                m = engine.ASSIGNMENT.search(line)
                if m and not any(x in m.group(3).strip().lower() for x in engine.PLACEHOLDERS):
                    found.append((path, "literal-secret-assignment"))
                    break
    if found:
        for p, label in found:
            print(p + " [" + label + "]", file=sys.stderr)
        fail("Target commit Secret Scan failed; values were not printed.")


def diff_files(current, target):
    creates, deletes = [], []
    for path in sorted(set(current) | set(target)):
        old, new = current.get(path), target.get(path)
        changed = bool(old and new and (
            old["sha256"] != new["sha256"]
            or int(old["size"]) != int(new["size"])
            or str(old.get("mime_type") or "application/octet-stream") != str(new.get("mime_type") or "application/octet-stream")
        ))
        if old and (not new or changed):
            deletes.append({"path": path, "expected_sha256": old["sha256"]})
        if new and (not old or changed):
            creates.append({"path": path, "sha256": new["sha256"], "size": new["size"],
                            "mime_type": new["mime_type"], "content_base64": base64.b64encode(new["bytes"]).decode("ascii")})
    return creates, deletes


def make_batches(creates, deletes, folder_id, folder_name, project, target):
    paths = {}
    for x in creates:
        paths.setdefault(x["path"], {})["c"] = x
    for x in deletes:
        paths.setdefault(x["path"], {})["d"] = x
    groups, group, size = [], [], 0
    for path in sorted(paths):
        n = int(paths[path].get("c", {}).get("size", 0))
        if n > MAX_FILE:
            fail("Target file exceeds 2 MiB MDM limit: " + path)
        if group and (len(group) >= MAX_PATHS or size + n > MAX_BATCH):
            groups.append(group); group=[]; size=0
        group.append(path); size += n
    if group:
        groups.append(group)
    result = []
    for i, group in enumerate(groups, 1):
        cs = [paths[p]["c"] for p in group if "c" in paths[p]]
        ds = [paths[p]["d"] for p in group if "d" in paths[p]]
        preview = {"mode":"PREVIEW", "folder_id":folder_id, "folder_name":folder_name,
                   "project_name":project, "reason":"ROLLBACK", "target_commit":target,
                   "create_files":[{k:x[k] for k in ("path","sha256","size","mime_type")} for x in cs],
                   "delete_files":ds}
        apply = dict(preview); apply["mode"]="APPLY"; apply["create_files"]=cs
        body_size = len(json.dumps(apply, ensure_ascii=False, indent=2)) + 300
        if body_size > MAX_ISSUE:
            fail("Batch exceeds safe GitHub Issue body limit; split smaller. Never truncate blob bytes.")
        result.append({"batch_number":i,"path_count":len(group),"create_count":len(cs),"delete_count":len(ds),
                       "create_bytes":sum(x["size"] for x in cs),"estimated_apply_issue_body_chars":body_size,
                       "preview_request":preview,"apply_request_template":apply})
    return result


