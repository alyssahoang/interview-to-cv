#!/usr/bin/env python3
"""Install the interview-to-cv skill for Claude Code, Codex or both.

  python install.py                    both tools
  python install.py --target claude    Claude Code only  (~/.claude/skills)
  python install.py --target codex     Codex only        (~/.agents/skills)

Run it again to update. Your career files are never touched.
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

NAME = "interview-to-cv"
SOURCE = Path(__file__).resolve().parent / "skills" / NAME
FOLDERS = {"claude": (".claude", "Claude Code", f"/{NAME}"), "codex": (".agents", "Codex", f"${NAME}")}


def is_ours(folder: Path) -> bool:
    try:
        return f"name: {NAME}" in (folder / "SKILL.md").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False


def install(target: str, home: Path) -> bool:
    folder, label, call = FOLDERS[target]
    dest = home / folder / "skills" / NAME
    if dest.is_symlink() or (dest.exists() and not is_ours(dest)):
        print(f"SKIP  {dest} exists and is not this skill. Move it, then run again.")
        return False
    # Copy beside the old version first, so a failed copy leaves the old one working.
    fresh, old = dest.with_name(f".{NAME}-new"), dest.with_name(f".{NAME}-old")
    for leftover in (fresh, old):
        if leftover.exists():
            shutil.rmtree(leftover)
    shutil.copytree(SOURCE, fresh, ignore=shutil.ignore_patterns("__pycache__"))
    # The real interpreter: Codex's Windows sandbox cannot start the Microsoft Store shortcut.
    base = Path(sys.base_prefix) / "python.exe"
    python = base if os.name == "nt" and sys.prefix == sys.base_prefix and base.is_file() else Path(sys.executable)
    (fresh / "python.txt").write_text(str(python) + "\n", encoding="utf-8")
    if dest.exists():
        dest.rename(old)
    try:
        fresh.rename(dest)
    except OSError:
        if old.exists():
            old.rename(dest)
        raise
    if old.exists():
        shutil.rmtree(old)
    print(f"OK    {label}: {dest}\n      Start a new session and type {call}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Install the interview-to-cv skill.")
    ap.add_argument("--target", choices=["claude", "codex", "both"], default="both")
    ap.add_argument("--home", type=Path, default=Path.home(), help=argparse.SUPPRESS)
    args = ap.parse_args()
    if sys.version_info < (3, 10):
        print("Python 3.10 or newer is needed.")
        return 1
    targets = list(FOLDERS) if args.target == "both" else [args.target]
    done = [install(t, args.home) for t in targets]
    print("\nChecking this computer:", flush=True)
    ready = subprocess.run([sys.executable, str(SOURCE / "scripts" / "cv.py"), "doctor"]).returncode == 0
    return 0 if all(done) and ready else 1


if __name__ == "__main__":
    sys.exit(main())
