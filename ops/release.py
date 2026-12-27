"""Check the exact Cloud Run upload and deploy only with an explicit target."""

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = [
    "app/**/*.py",
    "web/src/**/*.ts",
    "web/src/**/*.tsx",
    "web/src/**/*.css",
    "web/public/*.png",
    "web/public/pickup-groceries.webp",
    "web/public/pickup-stores.webp",
    "web/public/*.svg",
    "web/public/*.webmanifest",
    "web/public/*.js",
    "web/index.html",
    "web/studio.html",
    "web/vite.config.ts",
    "web/tsconfig.json",
    "web/shell.mjs",
    "web/worker.js",
    "web/package.json",
    "web/package-lock.json",
    "Dockerfile",
    "requirements.txt",
    ".dockerignore",
]
REQUIRED = {"GOOGLE_CLOUD_PROJECT", "FIREBASE_API_KEY", "FIREBASE_APP_ID", "FIREBASE_APP_CHECK_KEY"}
OPTIONAL = {"TINKILI_OWNER_EMAILS"}


def config(path, *, require_owners=False):
    if not __package__:
        sys.path.insert(0, str(ROOT))
    from app.platform.owners import allowlist

    settings = json.loads(path.read_text())
    if (
        not isinstance(settings, dict)
        or set(settings) - REQUIRED - OPTIONAL
        or REQUIRED - settings.keys()
    ):
        raise ValueError(
            "Use just the keys from ops/cloud.example.json. Sarvam belongs in Secret Manager."
        )
    for k, v in settings.items():
        if (
            not isinstance(v, str)
            or "\n" in v
            or (k in REQUIRED and (not v.strip() or v.startswith(("replace-", "your-"))))
        ):
            raise ValueError(f"Fill in {k} first.")
    if not re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", settings["GOOGLE_CLOUD_PROJECT"]):
        raise ValueError("Check the dedicated project ID.")
    try:
        owners = allowlist(settings.get("TINKILI_OWNER_EMAILS", ""))
    except RuntimeError as exc:
        raise ValueError(str(exc)) from exc
    if require_owners and not owners:
        raise ValueError("No persistent owners configured. Check TINKILI_OWNER_EMAILS.")
    return {**settings, "TINKILI_MODE": "cloud"}


def preflight():
    files = {p.relative_to(ROOT).as_posix() for pattern in PATTERNS for p in ROOT.glob(pattern)}
    actual = set(
        subprocess.check_output(
            ["gcloud", "meta", "list-files-for-upload"], cwd=ROOT, text=True
        ).splitlines()
    )
    if actual != files or any((ROOT / p).is_symlink() for p in files):
        raise ValueError(
            f"Upload mismatch. Check the ignore rules. Unexpected {sorted(actual - files)}, missing {sorted(files - actual)}"
        )
    for name in (
        "app/main.py",
        "app/studio.py",
        "app/orders/lifecycle.py",
        "web/src/main.tsx",
        "web/studio.html",
        "web/src/studio/studio.tsx",
        "web/public/manifest.webmanifest",
        "Dockerfile",
        "requirements.txt",
        "web/package-lock.json",
    ):
        if name not in files:
            raise ValueError(f"Missing {name}")
    print(
        f"Validated {len(files)} deployment files. No local data, .env files or cloud configuration will be uploaded."
    )


def command(
    settings, version, env_file, checkout_version=None, *, memory_version=None, webhook_version=None
):
    project = settings["GOOGLE_CLOUD_PROJECT"]
    if not re.fullmatch("[1-9][0-9]*", version):
        raise ValueError("Enter the numeric version of the tinkili-sarvam secret.")
    secrets = [f"SARVAM_API_KEY=tinkili-sarvam:{version}"]
    if checkout_version is not None:
        if not re.fullmatch("[1-9][0-9]*", checkout_version):
            raise ValueError("Use a numeric version for the Razorpay Test secrets.")
        secrets.extend(
            [
                f"RAZORPAY_TEST_KEY_ID=tinkili-razorpay-test-id:{checkout_version}",
                f"RAZORPAY_TEST_KEY_SECRET=tinkili-razorpay-test-secret:{checkout_version}",
            ]
        )
    if webhook_version is not None and checkout_version is None:
        raise ValueError("Test webhook requires --razorpay-test-version.")
    for number, binding in (
        (memory_version, "TINKILI_MEMORY_KEY=tinkili-memory-key"),
        (webhook_version, "RAZORPAY_TEST_WEBHOOK_SECRET=tinkili-razorpay-test-webhook"),
    ):
        if number is not None:
            if not re.fullmatch("[1-9][0-9]*", number):
                raise ValueError(f"Use a numeric version for {binding.split('=')[0]}.")
            secrets.append(f"{binding}:{number}")
    cmd = [
        "gcloud",
        "run",
        "deploy",
        "tinkili",
        f"--project={project}",
        "--region=asia-south1",
        "--source=.",
        "--allow-unauthenticated",
        "--ingress=all",
        f"--service-account=tinkili-runtime@{project}.iam.gserviceaccount.com",
        "--min-instances=0",
        "--max-instances=2",
        "--concurrency=12",
        "--timeout=90s",
        "--memory=1Gi",
        "--cpu=1",
        f"--env-vars-file={env_file}",
        "--update-secrets=" + ",".join(secrets),
    ]
    if checkout_version is None:
        cmd.append(
            "--remove-secrets=RAZORPAY_TEST_KEY_ID,RAZORPAY_TEST_KEY_SECRET,RAZORPAY_TEST_WEBHOOK_SECRET"
        )
    return cmd


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--secret-version", default="1")
    parser.add_argument("--razorpay-test-version")
    parser.add_argument("--memory-key-version")
    parser.add_argument("--razorpay-webhook-version")
    parser.add_argument("--require-owners", action="store_true")
    parser.add_argument("--deploy-to", metavar="PROJECT_ID")
    opts = parser.parse_args()
    preflight()
    if not opts.config:
        if any(
            (
                opts.deploy_to,
                opts.require_owners,
                opts.memory_key_version,
                opts.razorpay_webhook_version,
                opts.razorpay_test_version,
            )
        ):
            parser.error("Provide --config to check a release configuration.")
        print("Preflight only. No cloud resources changed.")
        return
    if opts.deploy_to and not opts.memory_key_version:
        parser.error(
            "Deploying needs --memory-key-version: without a shared key, learned names, "
            "report rules and product-choice tickets stop matching across instances."
        )
    settings = config(opts.config, require_owners=opts.require_owners)
    if not opts.memory_key_version:
        print("Shared memory key binding unchanged. Persistence across instances unverified.")
    if opts.razorpay_test_version and not opts.razorpay_webhook_version:
        print("Test webhook binding unchanged. Callback delivery unverified.")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "runtime.yaml"
        path.write_text(json.dumps(settings))
        cmd = command(
            settings,
            opts.secret_version,
            path,
            opts.razorpay_test_version,
            memory_version=opts.memory_key_version,
            webhook_version=opts.razorpay_webhook_version,
        )
        if opts.deploy_to is None:
            print("Dry run for", settings["GOOGLE_CLOUD_PROJECT"], "in asia-south1. No deployment.")
            return
        if opts.deploy_to != settings["GOOGLE_CLOUD_PROJECT"]:
            parser.error("Target does not match the configuration.")
        subprocess.run(cmd, check=True, cwd=ROOT)


if __name__ == "__main__":
    main()
