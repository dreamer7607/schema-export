#!/usr/bin/env python3
"""Validate service-local configuration and export safe GitHub Actions outputs."""
from __future__ import annotations
import json
import os
import pathlib
import re
import sys

CONFIG_PATH = pathlib.Path(os.environ.get("UNDO_REDO_CONFIG", ".github/undo-redo-config.json"))


def load() -> dict:
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception as exc:
        raise SystemExit("ERROR: Undo/Redo service configuration is missing or invalid: " + type(exc).__name__)
    if config.get("schema_version") != 1:
        raise SystemExit("ERROR: Unsupported Undo/Redo service configuration schema.")
    for key in ("drive_folder_id", "drive_folder_name", "project_name", "manifest_path", "state_issue_title", "mdm_repository"):
        if not isinstance(config.get(key), str) or not config[key].strip():
            raise SystemExit("ERROR: Missing configuration field: " + key)
    if not isinstance(config.get("control_issue_number"), int) or config["control_issue_number"] < 1:
        raise SystemExit("ERROR: Invalid control_issue_number.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,}", config["drive_folder_id"]):
        raise SystemExit("ERROR: Invalid configured Drive folder ID.")
    if config["manifest_path"].startswith("/") or ".." in pathlib.PurePosixPath(config["manifest_path"]).parts:
        raise SystemExit("ERROR: Unsafe manifest path.")
    if int(config.get("retention_days", 0)) != 90:
        raise SystemExit("ERROR: Undo/Redo retention must be exactly 90 days.")
    return config


def main() -> None:
    config = load()
    if len(sys.argv) > 1 and sys.argv[1] == "github-output":
        out = os.environ.get("GITHUB_OUTPUT")
        if not out:
            raise SystemExit("ERROR: GITHUB_OUTPUT is missing.")
        with open(out, "a", encoding="utf-8") as f:
            for key in ("drive_folder_id", "drive_folder_name", "project_name", "manifest_path", "state_issue_title", "mdm_repository", "control_issue_number"):
                f.write(key + "=" + str(config[key]).replace("\n", " ") + "\n")
    else:
        print(json.dumps({k: config[k] for k in ("drive_folder_name", "project_name", "manifest_path", "retention_days")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
