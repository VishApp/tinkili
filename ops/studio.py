"""Deploy the private Studio or open a local, owner-authenticated connection."""

import argparse
import json
import re
import ssl
import subprocess
import threading
import time
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

READ_ONLY = {
    "/api/studio/shops",
    "/api/studio/activity",
    "/api/studio/usage",
    "/api/studio/learning",
    "/api/studio/requests",
}
WRITABLE = {"/api/studio/status", "/api/studio/rules", "/api/studio/usage/reset"}


def run(*args):
    return subprocess.check_output(["gcloud", *args], text=True).strip()


def deploy(project, flags):
    from google.auth.transport.requests import Request
    from google.oauth2.id_token import verify_oauth2_token

    identity = verify_oauth2_token(run("auth", "print-identity-token"), Request())
    operator = sha256(identity["sub"].encode()).hexdigest()
    policy = json.loads(run("projects", "get-iam-policy", project, "--format=json"))
    if not identity.get("email_verified") or not any(
        entry["role"] == "roles/owner"
        and "user:" + identity["email"] in entry["members"]
        and "condition" not in entry
        for entry in policy["bindings"]
    ):
        raise SystemExit("Only the signed-in project owner can provision Studio.")
    from release import ROOT, preflight

    preflight()
    env = f"GOOGLE_CLOUD_PROJECT={project},STUDIO_AUDIENCE={identity['aud']},STUDIO_OPERATOR={operator}"
    subprocess.run([
        "gcloud", "run", "deploy", "tinkili-studio", *flags, f"--source={ROOT}",
        "--no-allow-unauthenticated", "--invoker-iam-check", "--clear-secrets",
        f"--service-account=tinkili-studio@{project}.iam.gserviceaccount.com",
        "--min-instances=0", "--max-instances=1", "--cpu=1", "--memory=512Mi",
        "--concurrency=8", "--timeout=60s", "--command=python",
        "--args=-m,uvicorn,app.studio:app,--no-access-log,--no-proxy-headers,--host,0.0.0.0,--port,8080",
        "--set-env-vars=" + env, "--quiet",
    ], check=True, cwd=ROOT)


def serve(flags):
    service = run("run", "services", "describe", "tinkili-studio", *flags, "--format=value(status.url)")
    url = urlsplit(service)
    if url.scheme != "https" or not re.fullmatch(r"tinkili-studio-[a-z0-9.-]+\.run\.app", url.netloc):
        raise SystemExit("Check the private Cloud Run service URL.")
    local = "127.0.0.1:8196"
    trust = ssl.create_default_context()
    if Path("/etc/ssl/cert.pem").is_file():
        trust.load_verify_locations("/etc/ssl/cert.pem")
    lock = threading.Lock()
    token, refresh = "", 0.0

    def proof():
        nonlocal token, refresh
        with lock:
            if time.monotonic() >= refresh:
                token = run("auth", "print-identity-token")
                refresh = time.monotonic() + 240
            return token

    class Gateway(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def forward(self):
            path = urlsplit(self.path).path
            if self.headers.get_all("Host") != [local] or not self.path.startswith("/"):
                return self.send_error(403)
            if self.headers.get("Origin", "http://" + local) != "http://" + local:
                return self.send_error(403)
            if self.headers.get("Sec-Fetch-Site", "none") not in {"same-origin", "none"}:
                return self.send_error(403)
            api = path in WRITABLE or path in READ_ONLY
            if api:
                if self.headers.get("X-Tinkili-Studio") != "1":
                    return self.send_error(403)
            elif path not in {"/", "/tinkili.svg"} and not re.fullmatch(
                r"/assets/[a-zA-Z0-9_-]+\.(css|js)", path
            ):
                return self.send_error(404)
            body = None
            if self.command == "POST":
                length = self.headers.get("Content-Length", "")
                if path not in WRITABLE or self.headers.get("Content-Type") != "application/json":
                    return self.send_error(403)
                if not length.isdecimal() or len(length) > 4 or not 0 < int(length) <= 1024:
                    return self.send_error(413)
                body = self.rfile.read(int(length))
            link = HTTPSConnection(url.netloc, timeout=25, context=trust)
            try:
                signed = proof()
                headers = {"Authorization": "Bearer " + signed}
                if api:
                    headers.update({"X-Tinkili-Operator": signed, "X-Tinkili-Studio": "1"})
                if body:
                    headers["Content-Type"] = "application/json"
                link.request(self.command, self.path, body, headers)
                upstream = link.getresponse()
                data = upstream.read()
                self.send_response(upstream.status)
                for key in ("Content-Type", "Content-Security-Policy", "X-Frame-Options",
                            "X-Content-Type-Options", "Referrer-Policy"):
                    if value := upstream.getheader(key):
                        self.send_header(key, value)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except (OSError, HTTPException, subprocess.CalledProcessError):
                self.send_error(502, "Studio connection failed.")
            finally:
                link.close()

        do_GET = do_POST = forward

    with ThreadingHTTPServer(("127.0.0.1", 8196), Gateway) as server:
        print("Open http://" + local + "/ to use the private Studio.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="tinkili")
    parser.add_argument("--deploy", action="store_true")
    args = parser.parse_args()
    flags = ["--project=" + args.project, "--region=asia-south1"]
    if args.deploy:
        deploy(args.project, flags)
    else:
        serve(flags)
