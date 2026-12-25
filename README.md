# Tinkili

**Run a small shop by speaking or typing.** Tinkili is an installable mobile web app with a FastAPI server. A private sample shop opens immediately. The microphone starts only after a deliberate tap.

[Verification record](VERIFICATION.md) · [Cloud Run deployment](DEPLOY.md) · [Build plan](PLAN.md)

## Try a complete shift

1. Open the app. The sample shop has nine milk packs and recorded 84 sales of milk packs over seven full days. Tap **Why 15?** to see the arithmetic. Choose **Keep list updated** and confirm.
2. Say or type **Asha took 2 milk and 1 bread. ₹60 by UPI, rest on credit.** Check the names, quantities, price and payment before tapping **Confirm**. No bank transfer takes place.
3. Open **Stock** to see seven milk packs and five loaves. The watched buy list now calls for 17 packs. **Credit** shows Asha owes ₹176, including her previous ₹140. **Today** shows one ₹96 sale and ₹17 gross profit.
4. Say **Asha paid ₹60 by UPI**. Confirm and see ₹116 remaining. This collection adds no sales revenue. Open **History** to review or undo the latest change.
5. For a second customer, edit the bill and choose **Next customer**. Reopen a waiting bill to resume it. A late transcript stays with its original bill.
6. Open **History → Reset sample shop** for a fresh demonstration. Each demo expires after 24 hours.

| Task | Try it |
|---|---|
| Check a price or count | “Milk price” or “How many eggs are left?” |
| Correct an active bill | “Make that 3 milk” |
| Create or update stock | Stock → New item or choose an item → Edit. Enter unit, selling price, cost, aliases, barcode, shelf, count and expiry as needed. |
| Receive a delivery | “Received 12 blue milk” or use Receive stock to include cost, supplier, partial payment and batch expiry. |
| Track a request | “Asha asked for ₹140 credit” records an enquiry. A confirmed credit sale creates debt. |
| Review buying decisions | “What should I buy tomorrow?” or “What isn't moving?” |
| Compare activity | Today → 7 days or 30 days. Missing items records unfilled requests by pack. |

## Run locally

Use Python 3.12, uv, Node 22.18+ and npm. Use a recent Chrome or Chromium for the browser checks. From a clean copy of the project run the following.

```sh
./ops/start.sh
```

Open [the local counter](http://127.0.0.1:8185/). For voice, create an ignored `.env` from `.env.example` with `SARVAM_API_KEY`, or point `TINKILI_ENV_FILE` at an existing, private dotenv file. Restart after changing it. The key stays server-side. Without a key, manual controls and short local commands remain available. Set `REBUILD=1` to rebuild the web bundle after changing source. The local server accepts loopback connections only.

Use an HTTPS deployment for a different phone. In Chrome on Android, open the URL and use **Install app** or **Add to Home screen**. Installation is optional. This project does not produce an APK.

## What happens to an order

- The phone captures one utterance, trims quiet edges, stops after a pause or at 30 seconds and sends mono PCM. A user can stop or cancel early. No background microphone, speaker identification or audio archive.
- Common orders and lookups use a local server parser. For other inputs, Saaras transcribes speech, Translate bridges languages when needed, and Sarvam 105B proposes a structured action. An utterance can contain multiple sale items. Speech, interpretation and translation may be separate provider calls.
- The server resolves exact items and roles, rejects ambiguous quantities, calculates in integer paise, and previews the result on a copy of the ledger. A question returns immediately. A change requires a deliberate **Confirm** tap. A bare “yes” cannot post a sale.
- Only the last review for this signed-in shop is valid. A token expires after ten minutes or an India date change. A transaction rechecks the revision and applies the change once. Retrying a token after a lost response returns current state. Undo restores affected tables and preserves the previous receipt’s undone status.
- Each sale uses the earliest unexpired batch first, including batches dated today. Unknown purchase costs make gross profit partial. Existing receipts retain their original costs. Stock estimates depend on everything the shopkeeper actually records.

## What the assistant watches

The two-day target is twice the mean daily units sold, rounded up, over qualifying full in-stock days in the last seven days. The suggested purchase is the target less sellable units, floored at zero. A watch recalculates whenever the shop is read or a change is confirmed. A one-off entry decreases on receipt. No supplier message or order is sent.

Insights flag items with at most two sales units over 14 complete in-stock days, expired batches or ones due within three days, unpaid balances due and at least three recorded requests within seven days. Reports cover the current India day or rolling 7/30 calendar days including today. Slow sellers in these reports have at most one unit per seven days at the selected period’s scale. New and unavailable items are excluded. Sales, old collections and supplier payments are separate.

## Data boundaries and current limits

- Each cloud judge signs in anonymously and gets fictional records. Only verified, allowlisted Google accounts get a separate empty owner ledger. Each owner has their own shop. No staff sharing or cross-owner access.
- API and audio responses stay outside the service-worker cache. The tab stores unfinished bills and interrupted confirmations by shop. The preferred language persists in the browser. An already-open app retains edits offline. Saving, fetching balances and first opening a shop need a connection.
- All 23 language selections include core labels, sample order shortcuts and a Sarvam input route. Some forms and messages remain in English. A localized review can expand the English original. Use a fluent speaker before relying on a new language. Spoken replies, continuous capture and five-minute recordings are outside this build.
- Whole-unit quantities only. The sample targets a single counter. It does not reconcile bank statements, account for returns or GST, reserve stock, or verify a voice belongs to a named person. Use pack variants for different quantities.
- One transactionally updated snapshot per shop, 950 KiB limit, 100 recent actions retained and up to 60 shown. Reporting aggregates are separate. The server refuses an oversized write. A long-running commercial rollout needs an archival ledger, backups and a retention policy.
- Before a real pilot, finish the [staging checks](DEPLOY.md). The synthetic sample demonstrates software behavior. It cannot establish field accuracy or willingness to pay.
