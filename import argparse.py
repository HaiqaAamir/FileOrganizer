import argparse
import logging
import json
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple

#!/usr/bin/env python3
"""
organizer.py - Organize files in a target directory into categorized folders by extension.

Usage:
    python organizer.py --path /path/to/dir [--dry-run] [--log-file /path/to/log] [--rules-file /path/to/rules.json]

Notes:
    - By default only files directly in the provided directory are considered (no recursion).
    - Custom rules can be provided via a JSON file (mapping extension -> folder name) or by editing INLINE_CUSTOM_RULES below.
    - User-defined rules override default categories.
"""


# --------------------
# Configuration
# --------------------

# Default categories mapping (extension => folder name)
DEFAULT_CATEGORIES: Dict[str, str] = {
    ".pdf": "Documents",
    ".doc": "Documents",
    ".docx": "Documents",
    ".txt": "Documents",
    ".jpg": "Images",
    ".jpeg": "Images",
    ".png": "Images",
    ".gif": "Images",
    ".mp4": "Videos",
    ".mkv": "Videos",
    ".avi": "Videos",
    ".mp3": "Audio",
    ".wav": "Audio",
    ".zip": "Archives",
    ".rar": "Archives",
    ".py": "Code",
    ".cpp": "Code",
    ".js": "Code",
    ".html": "Code",
    ".css": "Code",
}

# Inline custom rules users can edit directly in the script.
# Keys must include the leading dot, e.g. ".pdf": "MyDocs"
INLINE_CUSTOM_RULES: Dict[str, str] = {
    # Example:
    # ".py": "PythonProjects"
}

# Default log file path
DEFAULT_LOG_FILE = Path("logs/actions.log")

# Destination folder for uncategorized / no-extension files
OTHERS_FOLDER = "Others"

# --------------------
# Helper functions
# --------------------


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Organize files in a directory by extension.")
    parser.add_argument("--path", required=True, help="Target directory to organize")
    parser.add_argument("--dry-run", action="store_true", help="Show actions without moving files")
    parser.add_argument("--log-file", default=str(DEFAULT_LOG_FILE), help="Path to log file")
    parser.add_argument("--rules-file", help="Optional JSON file with custom mapping rules ({\".ext\": \"FolderName\"})")
    return parser.parse_args()


def setup_logger(log_file: str) -> logging.Logger:
    log_path = Path(log_file)
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    except Exception:
        # If we cannot create parent log directory, fallback to current dir
        log_path = Path(log_file).name
    logger = logging.getLogger("organizer")
    logger.setLevel(logging.INFO)
    # Avoid duplicate handlers if setup_logger called multiple times
    if not logger.handlers:
        fmt = logging.Formatter("%(asctime)s\t%(levelname)s\t%(message)s", "%Y-%m-%dT%H:%M:%S")
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setFormatter(fmt)
        logger.addHandler(fh)
        ch = logging.StreamHandler()
        ch.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(ch)
    return logger


def load_rules(rules_file: Optional[str], inline_rules: Dict[str, str], defaults: Dict[str, str], logger: logging.Logger) -> Dict[str, str]:
    rules = defaults.copy()
    # Apply inline rules first (they override defaults)
    for k, v in inline_rules.items():
        if not k.startswith("."):
            logger.warning(f"Ignoring invalid inline rule key '{k}' (must start with a dot).")
            continue
        rules[k.lower()] = v
    # If a rules file is provided, try to load and apply (file overrides inline)
    if rules_file:
        try:
            p = Path(rules_file)
            if not p.exists():
                logger.error(f"Rules file not found: {rules_file}")
            else:
                with p.open("r", encoding="utf-8") as f:
                    j = json.load(f)
                if not isinstance(j, dict):
                    logger.error("Rules file must contain a JSON object mapping extensions to folder names.")
                else:
                    for k, v in j.items():
                        if not isinstance(k, str) or not k.startswith(".") or not isinstance(v, str):
                            logger.warning(f"Ignoring invalid rule in file: {k}: {v}")
                            continue
                        rules[k.lower()] = v
        except Exception as exc:
            logger.error(f"Failed to load rules file '{rules_file}': {exc}")
    return rules


def is_hidden(file: Path) -> bool:
    # Unix-style hidden files start with a dot. On Windows, use file attributes if needed (not implemented).
    return file.name.startswith(".")


def get_extension(file: Path) -> Optional[str]:
    name = file.name
    # Handle files like ".gitignore" => treat as no extension
    if name.startswith(".") and name.count(".") == 1:
        return None
    ext = file.suffix  # includes leading dot or empty
    return ext.lower() if ext else None


def map_extension_to_category(ext: Optional[str], rules: Dict[str, str]) -> str:
    if ext and ext in rules:
        return rules[ext]
    return OTHERS_FOLDER


def safe_create_dir(path: Path) -> Path:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except Exception:
        # If we cannot create the directory, let caller handle permissions by raising later
        pass
    return path


def unique_destination(dest_dir: Path, filename: str) -> Path:
    base = Path(filename).stem
    suffix = Path(filename).suffix
    candidate = dest_dir / filename
    counter = 1
    # If there's no suffix (no extension), suffix will be ''. Keep base as full name.
    while candidate.exists():
        candidate_name = f"{base}_{counter}{suffix}"
        candidate = dest_dir / candidate_name
        counter += 1
    return candidate


def move_file(src: Path, dest: Path, dry_run: bool, logger: logging.Logger) -> Tuple[str, Optional[str]]:
    """
    Move src to dest (dest is final path). Returns tuple(action, error_message).
    action: 'moved', 'skipped', 'error'
    """
    try:
        if dry_run:
            logger.info(f"(DRY-RUN) WOULD MOVE: {src} -> {dest}")
            return "skipped", None
        # Ensure destination directory exists
        safe_create_dir(dest.parent)
        # Move safely (shutil.move handles cross-filesystem)
        shutil.move(str(src), str(dest))
        logger.info(f"MOVED: {src} -> {dest}")
        return "moved", None
    except Exception as exc:
        logger.error(f"ERROR moving {src} -> {dest}: {exc}")
        return "error", str(exc)


def scan_directory(target: Path, logger: logging.Logger):
    """
    Yields Path objects for files directly in target directory (non-recursive).
    Ignores directories unless they are files (e.g., broken symlinks).
    """
    try:
        for entry in target.iterdir():
            try:
                if entry.is_file():
                    yield entry
                else:
                    # Skip directories silently
                    continue
            except PermissionError:
                logger.error(f"Permission denied accessing: {entry}")
                continue
            except Exception as exc:
                logger.error(f"Error accessing entry {entry}: {exc}")
                continue
    except Exception as exc:
        logger.error(f"Failed to scan directory '{target}': {exc}")
        return


# --------------------
# Main flow
# --------------------


def main():
    args = parse_args()
    logger = setup_logger(args.log_file)
    summary = {
        "scanned": 0,
        "moved": 0,
        "skipped": 0,
        "errors": 0,
    }

    target = Path(args.path).expanduser().resolve()
    if not target.exists():
        logger.error(f"Target directory does not exist: {target}")
        print_summary_and_exit(summary, logger, exit_code=1)
        return
    if not target.is_dir():
        logger.error(f"Provided path is not a directory: {target}")
        print_summary_and_exit(summary, logger, exit_code=1)
        return

    # Load rules
    rules = load_rules(args.rules_file, INLINE_CUSTOM_RULES, DEFAULT_CATEGORIES, logger)

    # Scan and process files
    try:
        for file_path in scan_directory(target, logger):
            summary["scanned"] += 1
            try:
                # Skip hidden files (optional - but requirement said handle hidden files; we will include them)
                # We'll include hidden files in organization, but treat ".gitignore" as no-extension file.
                ext = get_extension(file_path)
                category = map_extension_to_category(ext, rules)
                dest_dir = target / category
                safe_create_dir(dest_dir)
                dest_candidate = unique_destination(dest_dir, file_path.name)
                action, error = move_file(file_path, dest_candidate, args.dry_run, logger)
                if action == "moved":
                    summary["moved"] += 1
                elif action == "skipped":
                    # In dry-run, treat as skipped for counting
                    summary["skipped"] += 1
                elif action == "error":
                    summary["errors"] += 1
            except PermissionError:
                logger.error(f"Permission denied processing file: {file_path}")
                summary["errors"] += 1
            except Exception as exc:
                logger.error(f"Unexpected error processing file {file_path}: {exc}")
                summary["errors"] += 1
    except Exception as exc:
        logger.error(f"Failed during processing: {exc}")
        summary["errors"] += 1

    print_summary_and_exit(summary, logger, exit_code=0)


def print_summary_and_exit(summary: Dict[str, int], logger: logging.Logger, exit_code: int = 0):
    scanned = summary.get("scanned", 0)
    moved = summary.get("moved", 0)
    skipped = summary.get("skipped", 0)
    errors = summary.get("errors", 0)
    print()
    print("Summary:")
    print(f"  Total files scanned: {scanned}")
    print(f"  Files moved: {moved}")
    print(f"  Files skipped: {skipped}")
    print(f"  Errors encountered: {errors}")
    logger.info(f"SUMMARY: scanned={scanned}\tmoved={moved}\tskipped={skipped}\terrors={errors}")
    # Normal exit
    return


if __name__ == "__main__":
    main()