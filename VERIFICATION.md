# Tinkili verification · 25 December 2026

**Ready for a staging deployment review.** The local app and the Linux container passed the checks below. A public judge URL, live Firebase authentication and a real Android field test are still outstanding.

| Check | Result |
|---|---|
| Python · FastAPI, shop rules, language, auth, storage | 190 tests passed with 92% statement coverage. No failures or skips in the emulator run. |
| Generated sale combinations | A property test varied milk, bread and the paid share across 70 examples. Revenue equaled cash/UPI plus credit and margin equaled sales less batch costs. |
| Web build and unit tests | Clean npm install, TypeScript and production Vite build passed. Three Node tests passed for language labels, independent bills and voice capture. |
| Chromium | Phone and desktop flows passed, including 23 language layouts, bill parking, quantity changes, inventory, balances, supplier payments, demand, undo, offline drafts and retry. Checked sticky review controls at 360 × 740 and 360 × 480. |
| Interrupted save | Dropped a real response after the transaction committed. Reloaded, retried the same token, and verified one increment to the ledger revision. |
| Browser microphone | Denial, cancel, silent input and switching to typing preserved text and caused zero uploads. Test devices supplied silence or a synthetic clip. |
| Live Sarvam | The full English test below passed twice. A Malayalam free-form order returned the intended two line items from 105B. Malayalam, Hindi and Urdu previews showed ₹96 with the matching items. A translation preserved ₹28 and shelf B2. |
| Locale checks | In all 23 selections, the displayed two-item shortcut and milk-price lookup resolved without a paid model. This does not measure accuracy for free speech in each language. |
| Authentication | Verified local cookie isolation and expiry. The Firebase Admin SDK verified locally signed test tokens with synthetic key and account responses. Wrong app, audience, expiry, revocation, unlisted owner and missing credentials were rejected. |
| SQLite and Firestore emulator | Transaction rollback, isolation, concurrent confirmations, snapshot size, expiry, spending races and India midnight reset passed. Direct client reads and writes under the supplied rules were denied. The full watch → sale → retry → undo flow also passed against Firestore. |
| Deployment | Built a Linux AMD64 image, started it as a nonroot user with a read-only filesystem and isolated network, and verified the web shell, manifest, worker, checkout and duplicate confirmation. A Cloud Run environment missing configuration was rejected. |
| Source and dependencies | Ruff passed. npm audit and pip-audit of the locked Python runtime reported no known vulnerabilities during these runs. The gcloud upload contained exactly 37 expected files. A dry run accepted a matching synthetic configuration and rejected a mismatched target. |

## A real speech request through the counter

A fictional English order was generated for testing. Chromium fed the recording through the same microphone code used for a live order. The browser trimmed the clip, uploaded PCM to the local server and the server called Saaras. The returned transcript was “Asha took 2 milk and 1 bread, 60 rupees by UPI. Rest on credit.”

The review showed ₹96. The server still had revision zero. After one explicit confirmation the ledger showed one sale, ₹60 UPI, ₹36 credit, ₹17 gross profit, seven milk packs, five loaves and ₹176 outstanding for Asha. A separate test verified the watched purchase changed from 15 to 17. A complete stockout preserved the seven-day demand estimate, and receiving six then reduced the recommendation from 24 to 18.

## Repeat the checks

Use a clean test environment, Node 22.18+ or newer and a recent Chromium or Google Chrome. The browser runner uses Playwright’s installed Chromium or the local Chrome channel. Start the Firebase emulator with Java and the Firebase CLI in one terminal. Then run the suite from the project root in a second terminal.

```sh
firebase emulators:start --config ops/firebase.json --only firestore --project demo-tinkili
```

```sh
TINKILI_TEST_EMULATOR=127.0.0.1:8787 ./ops/verify.sh
./ops/container-check.sh
python3 ops/release.py
```

Without the emulator address the Firestore-specific tests skip. The automated suite clears any real Sarvam key. The microphone test uses a dummy value to expose the controls and asserts no uploads. For a separate live speech check, use a local server with voice configured and the following command with a synthetic WAV of the same order. This consumes provider quota. The test clip and credentials are excluded from the source archive.

```sh
node web/tests/live-order.mjs http://127.0.0.1:8185 /absolute/path/to/synthetic-order.wav
```

## Open release checks

No Google Cloud resources or IAM grants were created. Live Google and anonymous sign-in, reCAPTCHA domain enrollment, Secret Manager binding, production Firestore access, proxy headers and the public HTTPS origin need verification in the target project. Test on a physical Android phone at a busy counter before claiming real-world recognition accuracy. No field pilot, native-language review of all 23 languages, or willingness-to-pay study has been performed.
