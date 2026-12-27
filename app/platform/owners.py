"""Offline release readiness check for a persistent, allowlisted counter."""

import argparse
import json
import re
from pathlib import Path


def allowlist(value):
    entries = {v.strip().casefold() for v in value.split(",") if v.strip()}
    if any(not re.fullmatch(r"[^@\s,*]+@[^@\s,*]+\.[^@\s,*]+", email) for email in entries):
        raise RuntimeError("Invalid TINKILI_OWNER_EMAILS. Use verified addresses separated by commas.")
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        settings = json.loads(args.config.read_text())
        addresses = allowlist(settings.get("TINKILI_OWNER_EMAILS", ""))
    except (ValueError, AttributeError, RuntimeError, OSError):
        parser.exit(2, "Invalid owner configuration. Check the local cloud configuration.\n")
    if not addresses:
        parser.exit(1, "Demo only. No owner accounts are configured for persistent counters.\n")
    print(f"Configured owner addresses: {len(addresses)}. Sign-in, permissions and backups unverified.")


if __name__ == "__main__":
    main()
