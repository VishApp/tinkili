# Tinkili verification · 27 December 2026

## Local checks with fictional shops

- The backend suite passed 1,089 tests with the Firestore emulator and a pinned local multilingual encoder. Tests include scripted model responses, real vector searches, confirmation, undo, isolation and payment checks. Some legacy cases select the offline parser explicitly. The browser regression suites use local records and controlled microphone inputs.
- Run `bash ops/verify.sh` for the local baseline. Set `TINKILI_TEST_EMULATOR` to the emulator host and port to include emulator-dependent tests. With a separate local server using a real Sarvam key, `python ops/check_semantic.py --port 8185` runs 15 preview scenarios and can incur provider charges. It does not confirm any operation.
- In three early runs, scores were 15, 13 and 15 out of 15. An egg delivery with a relative expiry failed and the next answer lacked a pending question. After tightening pack clarification, four more runs passed all 15 checks each. These are repeated scenarios, not independent estimates of accuracy.
- A synthetic Hindi audio bill initially failed on an invalid model-supplied date. Two subsequent Chrome checks with real Sarvam calls showed ₹96, ₹60 UPI and ₹36 credit after the correction. A separate customer recording compared two stores. A Malayalam credit question returned balances.
- Native Chrome detected speech without returning a transcript. The on-device path is confined to local evaluation. Simulated recognition events verify routing only.
- A synthetic weekly series had seven-day forecast error of 0 units versus 1.28 for the mean. On the noisy series, error rose to 10.11 versus 9.39. No real-shop forecast accuracy is claimed.

# Tinkili verification · 26 December 2026

[Open Tinkili](https://tinkili-956161247619.asia-south1.run.app/). The app runs on Cloud Run in Mumbai. Browser checks used Chrome with desktop and mobile viewports, fictional shop data and prerecorded synthetic input through the browser microphone interface. Razorpay ran in Test mode.

## Tap once and listen on demand

Public revision `tinkili-00015-d2w` and private Studio revision `tinkili-studio-00007-67v` served 100% of traffic. The hosted counter script, service worker, Studio HTML and Studio script matched the tested builds. The old English greeting returned 404 and the service worker listed no greeting files. The health endpoint returned 200. An unsigned shop request returned 401 and unsigned Studio usage returned 403.

- In local Chrome, ten separate microphone taps produced ten recordings and zero automatic playback requests, even with the old spoken replies preference enabled. A guided product review waited for confirmation. Follow-ups resolved the customer, balance and due date, then changed topic to stock. Two presses of **Listen** on one answer used one audio request, and playback left the mic off. This test used simulated audio and transcription with the real local planning endpoint.
- Checked keyboard input and the counter layout at 320, 360 and 1280 pixels, including English and Malayalam at 360 pixels. The full check passed 676 backend tests, 13 frontend unit tests, the production build and the browser suites. The hosted private Studio usage checks also passed.

## Per-account AI allowance

Cloud Run served all traffic on `tinkili-00014-cnt` and private `tinkili-studio-00006-k9z`. The public health check returned 200. An unsigned shop request returned 401. Public usage and reset requests returned 404 and 405 respectively. Unsigned private usage returned 403. The operator gateway rejected a reset with an empty JSON object with 422. Served Studio HTML and JavaScript matched the local build.

- Chrome exercised search, open, reset confirmation and cancel on deployed Studio without writing to live accounts. A local, isolated test confirmed the reset, switched between Users and Cost & usage, then refreshed. The new balance persisted, the other account stayed blocked and recorded costs stayed intact. Mobile checks included widths of 320 and 360 pixels.
- SQLite and the Firestore emulator covered both account caps, concurrent resets, stale submissions, pending usage receipts, older call counters, midnight rollover and shared limits. The full check passed 676 Python and 14 JavaScript tests plus the browser suites.
- A local Chrome test using simulated microphone, transcription and playback responses verified that disabling **Spoken replies** produced a sales answer without requesting playback. Two presses of **Listen** on the same answer requested audio once.

## Earlier hands-free controls and credit follow-ups

Cloud Run revision `tinkili-00013-6jq` served 100% of traffic. The public health API returned 200 and an unsigned shop request returned 401. The deployed service worker and all 11 bundled Aparna greetings matched the tested build byte for byte. An existing browser session showed **Update ready · Reload Tinkili** and loaded the new controls after one reload.

- The hosted Lakshmi Stores counter answered four typed turns in sequence. “Who owes me money?” showed one customer. “What was, like, their name?” showed Asha. “അവർ എത്ര രൂപ തരാനുണ്ട്?” showed Asha and ₹140. “When is the due date?” showed Asha and 2026-12-28. The screen stayed in English. No ledger edits were made.
- Local Chrome used recorded microphone input with the real Sarvam APIs. Three spoken turns in English and three in Malayalam each identified the same customer and amount. Audio replies acknowledged where to read the details without saying the name or balance. A physical phone and noisy shop were not tested.
- A separate Chromium test with simulated audio and server-issued speech tickets completed seven consecutive replies including clarification, changed to stock and stopped on a spoken command. A silent input kept listening past ten seconds, paused at twenty without an upload, and resumed across a change of counter tab. **End** cleared the previous report. A product review kept the control visible and disabled, with no automatic save.
- The full verification run passed 663 backend tests, 14 frontend unit tests, the production build and the browser suites. The account follow-up tests cover English, Malayalam and Hindi. Several pending credit requests can require a fresh selection because they lack stable account IDs.

## Earlier hands-free conversation and Malayalam replies

The public Cloud Run revision `tinkili-00012-ghk` served the full traffic allocation. The deployed service worker matched the tested build. Health returned 200 and an unsigned ledger request returned 401.

- In the hosted counter, the exact typed question “നമ്മുടെ ഷോപ്പിൽ നിന്ന് ആരെങ്കിലും ക്രെഡിറ്റ് അല്ലെങ്കിൽ കടങ്ങൾ വാങ്ങിച്ചായിരുന്നോ?” showed the one outstanding customer in the sample ledger, ₹140, and no supplier or purchase suggestion. Playback triggered a successful Malayalam synthesis call. The following new-item conversation obtained a name, ₹30 unit price and 12 packets. I cancelled at review.
- Private Studio revision `tinkili-studio-00004-tk9` served all traffic. In Chromium the **Guided step** filter matched two records. Refresh showed the updated usage. An unauthenticated Studio request returned 403 and the public usage path returned 404.
- Studio recorded the credit lookup at 20:52 IST with zero provider calls. Playback increased Bulbul from 10 to 11 calls and 935 to 975 characters. The playback estimate was ₹0.08. The two guided steps and product review ran locally. The model table counts provider calls across input modes. It does not group hands-free sessions or record the voice name.
- A local Chrome run with the real Sarvam APIs took four synthetic Malayalam audio clips through the microphone interface. Each playback ended before the next capture. All four replies transcribed back as Malayalam. The microphone stayed off at review and the browser sent zero confirmations. On the hosted URL App Check denied the automated browser profile. The hosted test used an accepted session, typed input and the playback control.
- A separate local browser kept the display in English with Malayalam speech, asked a sales question during product entry, continued the item, corrected a ₹45 price to ₹47 and confirmed. A fresh price question returned ₹47. Bulbul accepted the same Aparna speaker code for samples in the 11 direct languages and auto-detection identified each intended language. Identical timbre, fluency and noisy-shop accuracy remain unverified.

## Questions, shop memory and usage

The hosted test used `tinkili-00011-c54` and `tinkili-studio-00003-btg`, both serving all traffic in Mumbai. The public service worker matched the local build. The documented `/api/health` endpoint returned OK. Anonymous requests to private Studio returned 403 and the public app returned 404 for Studio and its usage and rules endpoints.

- On the public counter, a typed daily sales question followed by the Malayalam stock and refill question produced a seven-item table and two suggestions. The sample store showed nine milk packets available and 15 to buy, six loaves available and four to buy. A follow-up narrowed the table to milk. The itemised sales question returned no completed sales for that day.
- The typed Malayalam question “ഈ ആഴ്ചയിലെ ശരാശരി ബിൽ എത്രയാണ്?” returned ₹60.67 from ₹4,368 across 72 sample bills with six recorded days. I approved that one interpretation in the temporary sample shop and repeated it. The private activity view showed one Sarvam 105B call with an estimate of ₹0.04 and zero provider calls on the repeat. This measures interpretation only. Microphone transcription and spoken playback are metered separately.
- At 18:49 IST, Studio showed ₹5.51 in reservations across 80 provider calls. Earlier usage accounted for 78 calls and ₹5.43 without model details. The live usage and rules browser checks passed on the authenticated gateway. These figures exclude hosting and are estimates.

- On a local server with the real Sarvam integration, a mobile Chrome session entered two sample bills and opened the daily sales report. One tap started a synthetic Malayalam recording. The pause ended the turn, Saaras returned “ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?” and the counter showed stock and buying suggestions together in English. Playback started automatically. The shop had six milk packs and five loaves left. For two days it suggested 18 additional packs and five loaves. Neither the voice turn nor its follow-ups staged a bill.
- In the same browser, Sarvam 105B selected the average-bill calculation. The answer was ₹62 from ₹124 across two bills. After approving the wording and confirming another ₹40 sale, the same question used the remembered selection and returned ₹54.67 from ₹164 across three bills. A Malayalam question about average bills over the week and English questions about comparison with yesterday and current stock value produced different tables and charts.
- The API tests exercise rejected model output, omitted product variants and date filters, unapproved questions, correction, disabling, expiry, separate shops and stale amounts. Question memory stores an approved report selection per shop. It cannot add a calculation or retrain a provider model. Legacy usage has daily amounts and counts only. Detailed per-model and account coverage begins with metering.
- `node web/tests/usage.mjs http://127.0.0.1:8196/` and `node web/tests/rules.mjs http://127.0.0.1:8196/` exercise the owner gateway without saving changes. Local browser tests also covered approval, correction and disabling on a disposable database.

## Sales follow-ups, Aparna and Studio

The earlier public Mumbai service routed all traffic to `tinkili-00010-mp2`. Its service worker matched the verified local build. The private service routed all traffic to `tinkili-studio-00002-xs9`. Neither admin endpoints nor the Studio page or its entry script were served on the public origin.

- Two local test bills included three packets of milk and one loaf. Starting with the daily sales report, a recorded question went through the browser microphone and live Saaras. “Today, how many milk packet got sold?” returned **3 packets**. English audio began automatically. Seven days including seeded history showed 75. The follow-up about bread showed one loaf. A silent turn removed the prior answer and left the microphone available.
- Firebase App Check rejected a fresh automated Chrome profile. App Check stayed enabled. In the regular in-app browser, a read-only hosted test moved from the overall sales report to Milk, asked for clarification on an unlisted “meat” request, accepted the corrected wording and returned a milk-specific seven-day chart. Live English playback succeeded. The local microphone test used synthetic speech and the hosted test used typed requests and Listen.
- Studio displayed those six hosted events, including the change from sales to units and the catalogue clarification. The issues filter found the clarification even though the HTTP request succeeded. The event view omits raw transcripts, audio and ledger amounts. The directory includes separate fictional shops for different sessions. Its count does not represent adoption.
- Direct unauthenticated Studio access returned 403. The signed operator opened the directory through the local launcher. Unrelated origins and hostnames were rejected. One disposable expiring QA shop was suspended and restored, and both actions appeared in the live history with its ledger revision unchanged. No existing user's shop was suspended.
- Automated checks covered both databases, shop isolation, concurrent changes, open pickup orders, expired records, restricted photos and speech, invalid operator identity, event retention and telemetry failures. Temporary layout fixtures covered the Studio directory and controls from 320 to 1350 pixels wide.

## Spoken reports and order history

Cloud Run revision `tinkili-00009-wmp` received 100% of traffic in Mumbai. The hosted service worker matched the local build. A directory request without a session returned 401.

- In mobile Chrome, Saaras transcribed “Today, how many packets of milk we have sold?” A fresh test shop showed zero. In another isolated shop, a confirmed ₹96 bill for two milks and one bread produced **Milk · 2 packets sold**. Bulbul playback started automatically. The browser check verified playback, not pronunciation.
- The seven-day follow-up kept Milk selected and showed **74 packets**. The total included six seeded days of 12 packets each. Selecting the previous day on the chart showed 12. The restock view offered a 30-day estimate based on sales history and available inventory. These checks establish the calculation and interaction, not a sales increase.
- A spoken Malayalam question about today's sales produced an English report and English audio with English selected. Mute stopped playback and persisted after reload. Replaying the answer reused the cached audio. That earlier version required a tap for each turn.
- Four fictional pickup orders were visible to their customer and shopkeeper. Both views opened with compact summaries. Expanding an order revealed line items. Filters separated two active and two past orders, then showed four past orders after cancellation. The hosted browser check covered light and dark themes at widths of 390 and 320 pixels. Local checks also covered keyboard operation, payment and pickup.

## AI limits and checkout recovery

Daily limits reset at midnight IST. Each account gets up to 100 provider calls or ₹15 of estimated usage, whichever comes first. Each IP shares 300 calls or ₹50. The app-wide estimate remains capped at ₹100. A voice turn can use multiple calls.

Cloud Run revision `tinkili-00008-m5b` received 100% of traffic in Mumbai. Its service worker matched the local production build. Unsigned directory and list requests returned 401.

- SQLite and the Firestore emulator both accepted a 21st provider call against the previous counter format, preserving account, network and global totals. The new account and network cost counters started at deployment. Tests covered concurrent reservations and the midnight IST reset.
- In local mobile Chrome with the AI limit set to zero, a denied microphone request left the typed sales question intact. The sales report opened. A denied shopping list kept the query visible while the shopper selected two milks and one bread manually. Comparison returned ₹94 and ₹96.
- On the hosted app, a prerecorded Malayalam sales question produced an English answer. A spoken English grocery list returned the same two prices and a ₹96 server quote.
- In two isolated hosted browser sessions, a Razorpay Test checkout succeeded and the test browser dropped the verification request before it reached Tinkili. The customer selected **Check payment**. The server verified the capture and the shopkeeper saw the payment. Only one checkout opened. Packing, pickup PIN verification and the ₹96 sales report passed.

## Market checks

Cloud Run revision `tinkili-00007-fk2` received 100% of traffic in Mumbai. The app returned a healthy response, required an identity for the directory and list endpoint, and served the two catalogue images as WebP. The hosted service worker matched the local build.

A fresh mobile Chrome session sent recorded speech through the live microphone flow. Saaras returned “2 milk and 1 bread.” The app made one request for the list, displayed Daily Mart at ₹94 and Lakshmi Stores at ₹96, and retrieved a ₹96 server quote for Lakshmi Stores. Verification stopped at **Send order**, without creating an order or starting payment. A second session verified typed shopping, editing and saving a shop.

- The local browser tests covered adding another item to a list, changing quantities, switching stores, saving a favourite, returning to a draft, deciding whether to replace a basket, and a price change between comparison and checkout. A completed pickup made **Buy again** available. A new visit without a purchase showed **Everyday picks**.
- On a 320-pixel-wide Chromium viewport, the home and comparison screens fit in all 23 display languages. Screens were also checked in light and dark mode. Native speakers have not reviewed all translations.
- The API tests used English, Malayalam and Hindi lists. Each list was interpreted once across the public catalogues. Invitations could not open the comparison endpoint. An invited customer's completed pickup did not appear as the shopkeeper's repeat purchase.

## Store and product checks

- Phone-size Chromium verified discovery across four shops, the nearby-store question, price comparisons, separate baskets and selecting the same shop at the counter. A separate invitation is scoped to its issuing shop.
- The photo test selected a 1600 × 1000 image, checked the 1280 × 800 preview, changed the lighting and submitted it for review. Editing the price reused the upload. Confirmation made the image visible to shoppers. Confirmed removal revoked access. Camera capture and permission errors were checked with a virtual camera.
- SQLite and Firestore emulator tests covered invalid input, metadata stripping, staged expiry, cross-store references, revocation and undo. The shopper projection excludes cost, private aliases and accounting records.
- All 15 displayed product names were tested as search terms in all 23 display locales. These are deterministic lookup checks. They do not establish spoken accuracy or translation quality in a physical shop.

## Earlier hosted browser evidence

The previous deployment routed traffic to `tinkili-00005-k5w`. Fresh Chrome profiles exercised the public app. The tests used fictional records. The mobile emulation opened a rear-camera file chooser and the desktop camera used a virtual video device. No physical phone camera was tested.

- A browser selected an image, compared lighting, reviewed an edited price with one upload, confirmed the item and opened the enlarged image in the customer catalogue. After confirmed removal, the image disappeared from both views.
- A shopper compared the price of milk in three stores, switched between two separate baskets and used the nearby-store question without a basket request. Real local listings are available through an external Maps search. The site does not rank its four example stores by distance.
- Real Saaras requests detected separate Malayalam and Hindi audio clips. Both produced an English sales summary with English playback available. After deliberately changing the display language, a second check retrieved playable Malayalam and Hindi summaries.
- Two invited browser identities submitted distinct orders. Each saw only its own order, the counter received both and an unrelated workspace saw neither.

- **Speech to sale.** The hosted app sent a Hinglish order to Saaras v4 and opened a ₹96 review automatically. One tap recorded ₹60 UPI and ₹36 credit. The outstanding balance became ₹176. A separate English run asked for today's sales and played a Bulbul v4 Flash reply. The original amounts survived a reload.
- **Two devices.** One browser opened the counter and created a private customer link. A second browser joined, ordered two milk packs and one loaf, and completed Razorpay Test checkout. The server validated the callback and checked capture. The merchant packed, marked ready and completed the order with the customer PIN. Today showed one ₹96 sale and ₹17 gross profit.
- **Recovery.** A spoken shopping list created the same basket. The browser lost its verification request after completing test checkout and its tab was closed. The merchant recovered the captured payment using the provider order. The same customer identity joined again, supplied its PIN and collected the order. There was one sale.
- **Identity.** The public home and health endpoint returned 200. Direct unsigned requests to the ledger and order APIs returned 401. The hosted demo uses Firebase anonymous identities, App Check and private Firestore data. Both expiry policies are active. Owner sign-in is disabled.
- **Simultaneous visitors.** Two linked buyer profiles ordered ₹96 and ₹40 while the shopkeeper was in Stock. The merchant saw two incoming orders. Each buyer saw only their own order and a fourth independent browser saw neither. Credit returned a sales summary and Orders answered a price question without writing to the ledger.
- **Language.** English, Hindi and Malayalam sales summaries returned playable audio from the hosted service. This verifies the API and browser paths. It does not measure recognition in a crowded shop.

## Repeatable checks

| Check | Result |
|---|---|
| Python · FastAPI, shop rules, language, auth, storage | 618 tests passed with the Firestore emulator. A separate 617-test coverage run measured 94% of statements. |
| Generated sale combinations | A property test varied milk, bread and the paid share across 70 examples. Revenue equaled cash/UPI plus credit and margin equaled sales less batch costs. |
| Web build and unit tests | Clean npm install, TypeScript and production Vite build passed. Thirteen Node tests passed for language labels, independent bills, voice capture, shopping intent, search, matching and basket totals. |
| Chromium | Phone and desktop flows passed, including 23 language layouts, bill parking, quantity changes, inventory, balances, supplier payments, demand, undo, offline drafts and retry. Checked sticky review controls at 360 × 740 and 360 × 480. |
| Interrupted save | Dropped a real response after the transaction committed. Reloaded, retried the same token, and verified one increment to the ledger revision. |
| Browser microphone | Denial, cancel, silent input and switching to typing preserved text and caused zero uploads. Test devices supplied silence or a synthetic clip. |
| Live Sarvam | The full English test below passed twice. A Malayalam free-form order returned the intended two line items from 105B. Malayalam, Hindi and Urdu previews showed ₹96 with the matching items. A translation preserved ₹28 and shelf B2. |
| Locale checks | In all 23 selections, the displayed two-item shortcut and milk-price lookup resolved without a paid model. This does not measure accuracy for free speech in each language. |
| Authentication | Verified local cookie isolation and expiry. The Firebase Admin SDK verified locally signed test tokens with synthetic key and account responses. Wrong app, audience, expiry, revocation, unlisted owner and missing credentials were rejected. |
| SQLite and Firestore emulator | Transaction rollback, isolation, concurrent confirmations, snapshot size, expiry, spending races and India midnight reset passed. Direct client reads and writes under the supplied rules were denied. The full watch → sale → retry → undo flow also passed against Firestore. |
| Deployment | Built a Linux AMD64 image, started it as a nonroot user with a read-only filesystem and isolated network, and verified the web shell, manifest, worker, checkout and duplicate confirmation. A Cloud Run environment missing configuration was rejected. |
| Source and dependencies | Ruff passed. npm audit and pip-audit of the locked Python runtime reported no known vulnerabilities during these runs. The gcloud upload contained exactly 80 expected files. A dry run accepted a matching synthetic configuration and rejected a mismatched target. |

## A requested pack, a translated update and one pickup

In mobile Chromium, five anonymous requests for 1L coconut oil remained separate from the six 500ml bottles. Adding four 1L bottles at ₹210 each surfaced a stock update. A live Sarvam Translate request returned the invitation in Malayalam. The product name and ₹210 price were appended separately. The Hinglish copy path also passed a clipboard check. External sharing was skipped and the manual acknowledgement simulated. No customer message was sent.

One confirmed UPI pickup produced ₹210 sales, ₹30 gross profit and three 1L bottles remaining. The 500ml stock stayed at six. The browser preserved another open bill. API tests covered duplicate submissions, undo, ordinary sales, price and unit changes, aliases, expired batches, elapsed attribution windows and rejection of stale previews. This measures the software’s behaviour with fictional data. It does not establish increased sales.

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

Without the emulator address the Firestore-specific tests skip. The automated suite clears Sarvam and payment credentials. Its browser order test uses loopback simulation. Separate hosted runs exercised Razorpay Test and Sarvam directly. The microphone test uses a dummy value to expose the controls and asserts no uploads. For a separate live speech check, use a local server with voice configured and the following command with a synthetic WAV of the same order. This consumes provider quota. The test clip and credentials are excluded from the source archive.

```sh
node web/tests/live-order.mjs http://127.0.0.1:8185 /absolute/path/to/synthetic-order.wav
```

## Open release checks

Run a physical Android phone at a noisy counter before claiming real-world recognition accuracy. No field pilot, fluent-speaker review of all 23 language choices or willingness-to-pay study has been performed. The live trial supports test transactions only. There is no real-money settlement, unattended payment reconciliation, delivery integration or customer dispute workflow. Configure and verify owner sign-in separately before onboarding merchants.
