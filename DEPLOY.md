# Tinkili · Google Cloud release

**Current state** — Prepared and tested locally. Nothing has been deployed. Only a project owner or authorized operator should run the commands that change cloud resources.

## Target

One Cloud Run service named `tinkili` in Mumbai (`asia-south1`) serves the compiled PWA and FastAPI under one HTTPS origin. The public root is for judges. The shop API verifies Firebase identity and App Check. Firestore holds isolated shop snapshots and shared provider limits. Secret Manager injects a specific version of the Sarvam key.

## Before using a public URL

1. Pick a **dedicated, billing-enabled** Firebase / Google Cloud project. Set a budget alert and verify your active gcloud and Firebase CLI identities. Do not deploy the bundled Firestore rules to a project that serves other apps. The rules deny **all** direct browser reads and writes. Only the service account should access Firestore.
2. In Firebase, add a web app and enable [anonymous sign-in](https://firebase.google.com/docs/auth/web/anonymous-auth) for judges. Enable Google sign-in only if owner access is required. Create the default **Native mode** Firestore database in the intended region before configuring rules.
3. Register the web app with [App Check and reCAPTCHA Enterprise](https://firebase.google.com/docs/app-check/web/recaptcha-enterprise-provider). Use a web site key. Add the final Cloud Run hostname to reCAPTCHA and Firebase Auth authorized domains after the service URL is known. Keep the demo link private until those tests succeed. The server always checks both tokens.
4. Create a Secret Manager secret named `tinkili-sarvam` and add the key as the raw secret value, without a variable name or quotes. Use the console or a secure stdin workflow. Never put it in browser variables, Git, cloud.json or a command argument. Record its numeric version for the [Cloud Run secret binding](https://docs.cloud.google.com/run/docs/configuring/services/secrets).
5. Use the permissions listed in the [Cloud Run source deployment guide](https://docs.cloud.google.com/run/docs/deploying-source-code). The operator must be able to deploy from source, act as the runtime account and set public invocation. The build identity needs Cloud Run Builder. Check the project allows public Cloud Run invocation before giving out a judge link.

## Provisioning for that dedicated project

These commands change project configuration and IAM. Run once with the intended project selected explicitly, after approval. Skip creation for resources already present. Enable Firebase, Auth, App Check and Firestore as described above.

```sh
export PROJECT_ID='replace-with-dedicated-project-id'
export RUNTIME="tinkili-runtime@$PROJECT_ID.iam.gserviceaccount.com"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com firestore.googleapis.com secretmanager.googleapis.com \
  firebaseappcheck.googleapis.com identitytoolkit.googleapis.com recaptchaenterprise.googleapis.com \
  --project "$PROJECT_ID"

gcloud iam service-accounts create tinkili-runtime --project "$PROJECT_ID"
for role in roles/datastore.user roles/firebaseauth.viewer; do
  gcloud projects add-iam-policy-binding "$PROJECT_ID" \
    --member="serviceAccount:$RUNTIME" --role="$role"
done
gcloud secrets add-iam-policy-binding tinkili-sarvam --project "$PROJECT_ID" \
  --member="serviceAccount:$RUNTIME" --role=roles/secretmanager.secretAccessor

firebase deploy --config ops/firebase.json --project "$PROJECT_ID" \
  --only firestore:rules,firestore:indexes
```

The runtime needs Firebase user lookup for revocation checks. The project-level roles above are intended for this isolated project. Check [Firestore TTL policies](https://firebase.google.com/docs/firestore/ttl) for `expiresAt` on `tinkili_shops` and `tinkili_limits`. The API enforces access expiry immediately even when physical deletion is delayed.

## Validate first, then publish deliberately

Copy `ops/cloud.example.json` to `ops/cloud.json` locally. Set the same project ID, the Firebase web API key, the Firebase web app ID and the App Check Enterprise site key. The web settings are sent to the browser. Leave `TINKILI_OWNER_EMAILS` empty for judges only or give verified Google account email addresses separated by commas. Only the server sees that allowlist. No service account key file is needed.

```sh
python3 ops/release.py
python3 ops/release.py --config ops/cloud.json --secret-version 1
```

Both commands are local checks. The first compares the gcloud source upload against an allowlist. The second also checks the configuration and numeric secret version. Neither checks live IAM, billing or credentials. Change 1 to the intended version.

Only the next command with the matching explicit project ID builds and publishes a publicly reachable service. It sets a 90-second timeout, one CPU, 512 MiB, concurrency 12 and zero to two instances per revision. Cloud Run provides the port. Cloud mode will not start with missing Firebase values, missing Sarvam key or emulator overrides.

```sh
python3 ops/release.py --config ops/cloud.json --secret-version 1 --deploy-to "$PROJECT_ID"
URL="$(gcloud run services describe tinkili --project "$PROJECT_ID" --region asia-south1 --format='value(status.url)')"
curl -fsS "$URL/healthz"
curl -sS -o /dev/null -w '%{http_code}\n' "$URL/api/shop"
```

Expect a healthy service and **401** on the second request. The public shell alone is insufficient proof. Open the root URL in two clean browsers after domain registration. Run the sample flow from the README. Confirm one judge’s sale does not appear for the other. Test Google sign-in for a permitted and an unlisted account, including sign-out. Verify an owner sees no sample data. Check a new revision retains confirmed records.

## Before sharing with judges

- Verify Android Chrome install, clear and noisy speech, permission denied, manual typing, network loss during save, and a second customer interrupting the first. Confirm the microphone closes when the tab hides.
- Confirm API requests with missing or mismatched App Check tokens fail. Check the rightmost forwarded IP seen on **direct Cloud Run ingress** before relying on the IP cap. Revisit proxy handling if adding a load balancer.
- Inspect Cloud Logging for server errors. The app disables Uvicorn access logs and avoids recording raw audio or provider credentials. Do not enable request-body logging. Check Firestore reads, writes, TTL, reCAPTCHA and actual Sarvam usage before opening the link broadly.
- Every outbound call reserves a cost estimate first. The configured ceilings are 20 calls per UID, 100 per IP and ₹100 estimated aggregate per India day. These limits cover provider calls, including optional translation. They do not cap cloud invoices. Compare estimates against the provider’s current billing before using real inventory.
- For a rollback, route traffic to the last known good revision in Cloud Run. If a key is compromised, disable the compromised secret version, rotate the provider key, then deploy the new version. To take a demo offline, remove public invocation and confirm the root no longer opens anonymously.

The shareable judge URL is the service root after these checks. No passcode, test password or API key belongs in the submission.
