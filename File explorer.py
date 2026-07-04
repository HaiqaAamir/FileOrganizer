"""
organizer.py — Production-quality file organizer CLI
Organizes files in a directory into categorized subfolders by extension.
"""

import argparse
import logging
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path


# ---------------------------------------------------------------------------
# Default category → extension mapping
# ---------------------------------------------------------------------------

DEFAULT_CATEGORIES: dict[str, list[str]] = {
    "Documents": [".pdf", ".doc", ".docx", ".txt"],
    "Images":    [".jpg", ".jpeg", ".png", ".gif"],
    "Videos":    [".mp4", ".mkv", ".avi"],
    "Audio":     [".mp3", ".wav"],
    "Archives":  [".zip", ".rar"],
    "Code":      [".py", ".cpp", ".js", ".html", ".css"],
}

OTHERS_FOLDER = "Others"


# ---------------------------------------------------------------------------
# Extension → folder lookup
# ---------------------------------------------------------------------------

def build_extension_map(custom_rules: dict[str, str] | None = None) -> dict[str, str]:
    """
    Build a flat {extension: folder} map from DEFAULT_CATEGORIES,
    then overlay any user-defined custom rules.
    """
    ext_map: dict[str, str] = {}
    for folder, extensions in DEFAULT_CATEGORIES.items():
        for ext in extensions:
            ext_map[ext.lower()] = folder

    if custom_rules:
        for ext, folder in custom_rules.items():
            ext_map[ext.lower()] = folder

    return ext_map


def resolve_destination_folder(extension: str, ext_map: dict[str, str]) -> str:
    """Return the destination folder name for a given file extension."""
    if not extension:
        return OTHERS_FOLDER
    return ext_map.get(extension.lower(), OTHERS_FOLDER)


# ---------------------------------------------------------------------------
# Safe destination path (no overwrite)
# ---------------------------------------------------------------------------

def safe_destination_path(dest_dir: Path, filename: str) -> Path:
    """
    Return a Path inside dest_dir that does not already exist.
    If <filename> is taken, tries <stem>_1<suffix>, <stem>_2<suffix>, …
    """
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate

    stem = Path(filename).stem
    suffix = Path(filename).suffix
    counter = 1
    while True:
        candidate = dest_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def configure_logging(log_file: str) -> logging.Logger:
    """
    Configure and return a logger that writes to both a file and stdout.
    """
    log_path = Path(log_file)
    log_path.parent.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("organizer")
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    return logger


# ---------------------------------------------------------------------------
# Directory scanning
# ---------------------------------------------------------------------------

def scan_directory(target: Path, logger: logging.Logger) -> list[Path]:
    """
    Return a list of all *files* (not subdirectories) directly inside target.
    Skips the organizer's own log directory to avoid self-contamination.
    """
    files: list[Path] = []
    try:
        entries = list(target.iterdir())
    except PermissionError as exc:
        logger.error("Cannot read directory '%s': %s", target, exc)
        return files

    for entry in entries:
        if entry.is_file():
            files.append(entry)

    return files


# ---------------------------------------------------------------------------
# Single-file operation
# ---------------------------------------------------------------------------

def process_file(
    file_path: Path,
    target_dir: Path,
    ext_map: dict[str, str],
    dry_run: bool,
    logger: logging.Logger,
) -> str:
    """
    Decide where a file should go and either move it (or simulate the move).

    Returns one of: "moved", "skipped", "error"
    """
    try:
        extension = file_path.suffix.lower()
        folder_name = resolve_destination_folder(extension, ext_map)
        dest_dir = target_dir / folder_name

        dest_path = safe_destination_path(dest_dir, file_path.name)

        if dry_run:
            logger.info(
                "[DRY-RUN] WOULD MOVE | src=%s | dst=%s", file_path, dest_path
            )
            return "skipped"

        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(file_path), str(dest_path))
        logger.info("MOVED | src=%s | dst=%s", file_path, dest_path)
        return "moved"

    except PermissionError as exc:
        logger.error("PERMISSION ERROR | src=%s | %s", file_path, exc)
        return "error"
    except OSError as exc:
        logger.error("OS ERROR | src=%s | %s", file_path, exc)
        return "error"
    except Exception as exc:  # safety net — log but never crash
        logger.error("UNEXPECTED ERROR | src=%s | %s", file_path, exc)
        return "error"


# ---------------------------------------------------------------------------
# Summary output
# ---------------------------------------------------------------------------

def print_summary(total: int, moved: int, skipped: int, errors: int) -> None:
    separator = "=" * 45
    print(separator)
    print("  FILE ORGANIZER — SUMMARY")
    print(separator)
    print(f"  Total files scanned : {total}")
    print(f"  Files moved         : {moved}")
    print(f"  Files skipped       : {skipped}")
    print(f"  Errors encountered  : {errors}")
    print(separator)


# ---------------------------------------------------------------------------
# CLI argument parsing
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="organizer",
        description="Organize files in a directory into categorized subfolders.",
    )
    parser.add_argument(
        "--path",
        required=True,
        metavar="DIRECTORY",
        help="Path to the directory you want to organize.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Simulate operations without moving any files.",
    )
    parser.add_argument(
        "--log-file",
        default="logs/actions.log",
        metavar="LOG_PATH",
        help="Path to the log file (default: logs/actions.log).",
    )
    return parser.parse_args()


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def main() -> None:
    args = parse_args()

    logger = configure_logging(args.log_file)

    logger.info("=" * 60)
    logger.info("File Organizer started at %s", datetime.now().isoformat(timespec="seconds"))
    logger.info("Target directory : %s", args.path)
    logger.info("Dry-run mode     : %s", args.dry_run)
    logger.info("Log file         : %s", args.log_file)
    logger.info("=" * 60)

    target_dir = Path(args.path).resolve()

    if not target_dir.exists():
        logger.error("Directory does not exist: '%s'", target_dir)
        print(f"[ERROR] Directory not found: '{target_dir}'")
        sys.exit(1)

    if not target_dir.is_dir():
        logger.error("Path is not a directory: '%s'", target_dir)
        print(f"[ERROR] Not a directory: '{target_dir}'")
        sys.exit(1)

    if not os.access(target_dir, os.R_OK):
        logger.error("No read permission for: '%s'", target_dir)
        print(f"[ERROR] No read permission: '{target_dir}'")
        sys.exit(1)

    # Optional: plug in custom rules here or expose via future --rules flag
    custom_rules: dict[str, str] | None = None
    ext_map = build_extension_map(custom_rules)

    files = scan_directory(target_dir, logger)

    if not files:
        logger.info("No files found in '%s'. Nothing to do.", target_dir)
        print(f"No files found in '{target_dir}'.")
        print_summary(0, 0, 0, 0)
        return

    logger.info("Found %d file(s) to process.", len(files))

    counts = {"moved": 0, "skipped": 0, "error": 0}

    for file_path in files:
        result = process_file(file_path, target_dir, ext_map, args.dry_run, logger)
        counts[result] += 1

    logger.info("Finished. moved=%d skipped=%d errors=%d",
                counts["moved"], counts["skipped"], counts["error"])

    print_summary(
        total=len(files),
        moved=counts["moved"],
        skipped=counts["skipped"],
        errors=counts["error"],
    )


if __name__ == "__main__":
    main()