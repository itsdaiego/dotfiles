"""Schedule a file-only GitLab review queue refresh and local notifications.

Usage: python3 -I launchd.py install [--interval-minutes 30] | uninstall | status
Install only from the primary checkout after the shared configuration is updated.
"""

import argparse
import os
import plistlib
import subprocess
from pathlib import Path

LABEL = "com.daiego.review-queue"
PLIST_PATH = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
LOG_PATH = Path.home() / ".local/state/review-queue/refresh.log"
UPDATE = Path(__file__).resolve().with_name("update.py")
PYTHON = "/opt/homebrew/bin/python3"
PATH = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:" + str(Path.home() / ".local/bin")
DOMAIN = f"gui/{os.getuid()}"


def make_plist(interval_minutes):
    return {
        "Label": LABEL,
        "ProgramArguments": [PYTHON, "-I", str(UPDATE), "--notify"],
        "EnvironmentVariables": {"PATH": PATH},
        "RunAtLoad": True,
        "StartInterval": round(interval_minutes * 60),
        "StandardOutPath": str(LOG_PATH),
        "StandardErrorPath": str(LOG_PATH),
    }


def install(interval_minutes):
    if interval_minutes <= 0:
        raise ValueError("interval-minutes must be positive")
    PLIST_PATH.parent.mkdir(parents=True, exist_ok=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with PLIST_PATH.open("wb") as output:
        plistlib.dump(make_plist(interval_minutes), output)
    subprocess.run(["launchctl", "bootout", DOMAIN, str(PLIST_PATH)], capture_output=True)
    subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST_PATH)], check=True)
    print(f"Installed {LABEL}: refresh every {interval_minutes:g} minutes; log {LOG_PATH}")


def uninstall():
    subprocess.run(["launchctl", "bootout", DOMAIN, str(PLIST_PATH)], capture_output=True)
    PLIST_PATH.unlink(missing_ok=True)
    print(f"Removed {LABEL}; review queue Markdown kept.")


def status():
    loaded = subprocess.run(["launchctl", "print", f"{DOMAIN}/{LABEL}"], capture_output=True).returncode == 0
    print(f"agent loaded: {loaded}")
    if PLIST_PATH.exists():
        with PLIST_PATH.open("rb") as source:
            plist = plistlib.load(source)
        print(f"interval: {plist.get('StartInterval', 'legacy server')} seconds")
        print(f"command: {' '.join(plist.get('ProgramArguments', []))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["install", "uninstall", "status"])
    parser.add_argument("--interval-minutes", type=float, default=30)
    args = parser.parse_args()
    if args.command == "install":
        install(args.interval_minutes)
    elif args.command == "uninstall":
        uninstall()
    else:
        status()


if __name__ == "__main__":
    main()
