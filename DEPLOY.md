# Tinkili · Google Cloud release

[The judge demo is live](https://tinkili-956161247619.asia-south1.run.app/) in Mumbai. Use the public root for the event. Customer invitations grant private access and must stay out of submissions. This deployment uses anonymous Firebase sign-in, App Check, Firestore and Razorpay Test. Google owner login is disabled.

The project has a ₹200 billing alert with thresholds of ₹50, ₹100 and ₹200. These alerts do not switch off the service. Sarvam is metered separately. The application reserves an estimate before each provider request.

## Services

The public Cloud Run service `tinkili` in Mumbai (`asia-south1`) serves the compiled PWA and FastAPI under one HTTPS origin. The public root is for judges. The shop API verifies Firebase identity and App Check. Firestore holds isolated shop snapshots and shared provider limits. Secret Manager injects a specific version of the Sarvam key.

## Private Studio

The second Cloud Run service, `tinkili-studio`, runs in Mumbai and scales from zero to one instance. It uses a dedicated Firestore service account with no Sarvam or Razorpay keys. The public API does not mount Studio. Cloud Run requires an authenticated invoker. The application also checks the Google signature, audience and verified identity against the provisioned operator. Anonymous Firebase sessions and shop owner accounts cannot sign in to Studio.

On the operator's Mac, open [Open-Tinkili-Studio.command](ops/Open-Tinkili-Studio.command). It opens [Studio on this computer](http://127.0.0.1:8196/) using the signed-in Google Cloud CLI account. The browser receives no Google credential. Keep the terminal open and press Control-C to disconnect. Use a trusted device because other local processes can reach the connection while it is running. On other systems, run `python3 ops/studio.py` from the project root, then open the same loopback URL.

- **Shops** lists unexpired shop instances. Demo sessions have their own independent records. Match the short ID when names repeat. A suspension needs a reason and explicit confirmation. Pending pickups must finish first. Restore reopens access. The latest 30 changes stay with the shop until it expires.
- **Agent activity** shows up to 200 recent events over 24 hours, across the service or for a selected shop. Select an event for prior context, interpreted intent, source, language, HTTP status, latency, provider calls and estimated cost. Select **View issues** for clarifications, limits and failures. A successful response does not establish that a user agreed with it.
- **Cost & usage** shows today's IST spending limit and estimates, with 7 and 30 day windows. It reads daily spending reservations and call counters independently of the recent activity list. Usage reservations include failed calls. The monthly estimate uses complete metered days only. Older counters with no per-call detail are marked unattributed. Reconcile estimates with the provider invoice and check hosting separately in Google Cloud Billing.
- **Users** shows pseudonymous accounts that called an AI provider during the selected range, including their shop IDs and last recorded AI call. Opening a shop also shows its report rules. Review the topic, scope, period and view before approving or correcting a pending selection. Disable a rule to prevent reuse. Changes affect only that shop. Operators cannot see raw queries or rewrite product-specific rules to widen their scope.
- To restore one account’s AI allowance, open **Users**, search for the account ID in the limit message, expand the matching row and choose **Reset AI limit → Confirm reset**. If usage changed, refresh and check the account again. This restores up to 100 calls or ₹15 until midnight IST, whichever runs out first. Earlier spend and call records, network and platform caps, and Sarvam credits stay unchanged. The account shows the latest reset time and operator. The daily record retains the last 30 resets.
- The server records matched API requests with shop context, including non-agent routes. It keeps separate 24-hour request and agent windows. It omits raw prompts, transcripts, audio, account names, financial values and credentials. A Firestore TTL policy removes older events asynchronously. The read API enforces the window immediately. Each tracked event adds a Firestore write. Refreshing the directory and activity reads Firestore. Cloud Run scales down between visits.
- Daily global and per-account usage records expire after 30 IST dates. Network and spend guard counters retain seven dates. The unindexed usage field tracks model, duration or characters, available token receipts and outcome. A pending completion is unknown. Report selections expire after 30 days, and keyed fingerprints become unusable if the server key changes. These records use the existing limits collection TTL. They store neither audio nor question text.
- Activity covers requests after deployment. It cannot reconstruct past conversations or edit business records. The source is the shop ledger, inventory or catalogue. Studio shows a per-shop relationship graph derived from retained records and counts of confirmed intent examples. Only recorded relationships can appear. Costs are estimates, excluding hosting.

To provision a separate project, apply the Firestore configuration below, create a dedicated runtime account and run the deployment as the intended project owner from the project's Python environment. The deployment pins the signed-in owner's Google subject and client audience. Check the target and account before changing operators.

```sh
gcloud iam service-accounts create tinkili-studio --project "$PROJECT_ID"
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:tinkili-studio@$PROJECT_ID.iam.gserviceaccount.com" \
  --role=roles/datastore.user --condition=None
python3 ops/studio.py --project "$PROJECT_ID" --deploy
```

## Before using a public URL

1. Pick a **dedicated, billing-enabled** Firebase / Google Cloud project. Set a budget alert and verify your active gcloud and Firebase CLI identities. Do not deploy the bundled Firestore rules to a project that serves other apps. The rules deny **all** direct browser reads and writes. Only the service account should access Firestore.
2. In Firebase, add a web app and enable [anonymous sign-in](https://firebase.google.com/docs/auth/web/anonymous-auth) for judges. Enable Google sign-in only if owner access is required. Create the default **Native mode** Firestore database in the intended region before configuring rules.
3. Register the web app with [App Check and reCAPTCHA Enterprise](https://firebase.google.com/docs/app-check/web/recaptcha-enterprise-provider). Use a web site key. Add the final Cloud Run hostname to reCAPTCHA and Firebase Auth authorized domains after the service URL is known. Keep the demo link private until those tests succeed. The server always checks both tokens.
4. Create a Secret Manager secret named `tinkili-sarvam` and add the key as the raw secret value, without a variable name or quotes. Use the console or a secure stdin workflow. Never put it in browser variables, Git, cloud.json or a command argument. Record its numeric version for the [Cloud Run secret binding](https://docs.cloud.google.com/run/docs/configuring/services/secrets).
5. To enable test checkout, create two more secrets, `tinkili-razorpay-test-id` and `tinkili-razorpay-test-secret`. Give the runtime service account secret-level accessor permission on both. Use matching numeric secret versions. Live payment credentials are rejected. Omitting the test secret bindings disables hosted checkout.
6. Use the permissions listed in the [Cloud Run source deployment guide](https://docs.cloud.google.com/run/docs/deploying-source-code). The operator must be able to deploy from source, act as the runtime account and set public invocation. The build identity needs Cloud Run Builder. Check the project allows public Cloud Run invocation before giving out a judge link.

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

Only the next command with the matching explicit project ID builds and publishes a publicly reachable service. It sets a 90-second timeout, one CPU, 1 GiB, concurrency 12 and zero to two instances per revision. Cloud Run provides the port. Cloud mode will not start with missing Firebase values, missing Sarvam key or emulator overrides.

```sh
python3 ops/release.py --config ops/cloud.json --secret-version 1 --razorpay-test-version 1 --deploy-to "$PROJECT_ID"
URL="$(gcloud run services describe tinkili --project "$PROJECT_ID" --region asia-south1 --format='value(status.url)')"
curl -fsS "$URL/api/health"
curl -sS -o /dev/null -w '%{http_code}\n' "$URL/api/shop"
```

Expect a healthy service and **401** on the second request. The public shell alone is insufficient proof. Open the root URL in two clean browsers after domain registration. Run the sample flow from the README. Confirm one judge’s sale does not appear for the other. Test an invite across two browsers, then try the same link in a third. Confirm the third browser is denied. When owner access is enabled, test an allowed and an unlisted sign-in. Verify an owner sees no sample data. Check a new revision retains confirmed records.

## How online payment is checked

The server fixes the payable amount in paise and creates a Razorpay test order. It verifies the returned signature and fetches the captured payment from Razorpay before allowing packing. If the browser callback is lost, **Check payment** queries the [provider order’s payments](https://razorpay.com/docs/api/orders/fetch-payments/) using credentials on the server. The order, amount, currency, capture and refund state must match. Pending or unavailable results keep the reservation. For a real merchant launch, add payment webhooks, unattended reconciliation, refund support and monitoring.

## Before a public pilot

- Verify Android Chrome install, clear and noisy speech, permission denied, manual typing, network loss during save, and a second customer interrupting the first. Confirm the microphone closes when the tab hides.
- Confirm API requests with missing or mismatched App Check tokens fail. Check the rightmost forwarded IP seen on **direct Cloud Run ingress** before relying on the IP cap. Revisit proxy handling if adding a load balancer.
- Inspect Cloud Logging for server errors. The app disables Uvicorn access logs and avoids recording raw audio or provider credentials. Do not enable request-body logging. Check Firestore reads, writes, TTL, reCAPTCHA and actual Sarvam usage before opening the link broadly.
- Every outbound call reserves a cost estimate first. Each account can use up to 100 provider calls or ₹15 in estimates per day, whichever comes first. Each IP has a shared ceiling of 300 calls or ₹50. The app-wide estimate stays capped at ₹100. All limits reset at midnight IST. One voice request can use several calls, including optional translation. A denied reservation changes no counter. The response identifies the account, network or service limit in `X-Tinkili-Limit` and gives the seconds to reset in `Retry-After`. Manual controls and locally parsed requests remain available. They do not cap cloud invoices. Compare estimates against the provider’s current billing before using real inventory.
- For a rollback, route traffic to the last known good revision in Cloud Run. If a key is compromised, disable the compromised secret version, rotate the provider key, then deploy the new version. To take a demo offline, remove public invocation and confirm the root no longer opens anonymously.

The shareable judge URL is the service root after these checks. No passcode, test password or API key belongs in the submission.
