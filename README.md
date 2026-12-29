# Tinkili

**Run a neighbourhood shop by voice and let customers order from its shelves.** The shopkeeper speaks in their own language. Sarvam AI works out what they mean, Tinkili checks it against the shop's real items and prices, and nothing is saved until the shopkeeper confirms it.

| | |
|---|---|
| Shopkeeper counter | [tinkili.web.app/shopkeeper](https://tinkili.web.app/shopkeeper) |
| Customer shopping | [tinkili.web.app/customer](https://tinkili.web.app/customer) |
| Demo video | [Hinglish voice billing for kirana shops](https://youtu.be/ESlMNyCmsCk) |

Open the link on a phone or computer. No password or installation is needed. Each visitor gets an isolated set of four fictional stores, and temporary shop records expire after 24 hours. Payments run in Razorpay test mode, so no money moves.

[How it works](#how-it-works) · [Set it up](#set-it-up) · [Try it](#try-a-complete-shift) · [Repository layout](#repository-layout) · [Verification record](VERIFICATION.md) · [Cloud Run deployment](DEPLOY.md)

## Why it exists

Most neighbourhood shops in India keep bills, stock and customer credit in a notebook. Shopkeepers serve customers all day and rarely have time to type. Tinkili lets them speak a sale such as “Asha took 2 milk and 1 bread, ₹60 by UPI, rest on credit” in Hindi, Malayalam, English or another Indian language, then check and confirm it in one tap. The same shop can then answer “Who owes me money?” or “How much milk should I restock?” and let nearby customers order for pickup.

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-dark.svg">
  <img src="docs/architecture.svg" width="100%" alt="How Tinkili works: shopkeepers and customers use the web app; the server checks the visitor, hears the request with Saaras, shortlists matching products with an on-server vector search, lets Sarvam-105B propose an action, checks it against the shop, and saves to Firestore only after the shopkeeper confirms.">
</picture>

The red path is the only way data gets saved: through the shopkeeper's review. Customers never see a shop's private data.

### One request, step by step

“Asha took 2 milk and 1 bread, ₹60 by UPI, rest on credit.”

1. **Speak.** The shopkeeper taps the mic and talks in their own language.
2. **Hear.** Saaras v4 turns the speech into text.
3. **Find.** A vector search on the server shortlists the shop's matching products, such as milk and bread.
4. **Understand.** Sarvam-105B reads the request and the shortlist, and proposes a bill: items, quantities, UPI and credit.
5. **Check.** Tinkili matches it to the shop's real items, prices and stock, and calculates in whole paise.
6. **Review.** The shopkeeper sees the bill and confirms or fixes it.
7. **Save.** The bill, stock and Asha's credit update in Firestore. Bulbul can read the reply aloud.

### Sarvam AI in Tinkili

| Sarvam product | What it does in Tinkili | Code |
|---|---|---|
| Saaras v4 | Turns each spoken request into text, for shopkeepers and customers | [sarvam.py](app/assistant/sarvam.py) |
| Sarvam-105B | Understands the request and proposes a bill, stock change, report or basket | [planner.py](app/assistant/planner.py), [semantic_basket.py](app/orders/semantic_basket.py) |
| Sarvam Translate | Translates requests in the other 12 languages into English, and translates answers and stock-update invitations back into the shop's language | [language.py](app/assistant/language.py), [main.py](app/main.py) |
| Bulbul v4 Flash | Reads short answers aloud when the shopkeeper taps **Listen** | [spoken.py](app/assistant/spoken.py) |

### What runs where

| Part | Built with | Runs on |
|---|---|---|
| Web app | React and TypeScript | The user's browser, served by the server |
| Server | Python, FastAPI | Google Cloud Run, Mumbai (asia-south1) |
| Vector search | Multilingual MiniLM encoder (ONNX) and [sqlite-vec](app/assistant/catalogue_index.py) | Inside the server, no separate database |
| AI | Saaras, Sarvam-105B, Sarvam Translate, Bulbul | Sarvam AI API |
| Data | Firestore (SQLite locally) | Google Cloud |
| Sign-in and bot check | Firebase anonymous sign-in, App Check | Google Firebase |
| Payments | Razorpay | Test mode only |
| Studio | Private admin service | Separate Cloud Run service |

### Safe to try

- Every bill, stock change and credit entry waits for the shopkeeper to confirm. The AI proposes, Tinkili checks against real data, and a person decides.
- Every visitor gets their own sample shop. Invited customers only see the shop that invited them.
- AI spending is capped each day: ₹15 per visitor, ₹50 per network, ₹25 per shop and ₹100 for everyone.

### Languages

The screen language and the speech language are set separately. There are 23 choices. Every Indian-language choice has core labels, sample orders and a Sarvam speech route. Hindi and Malayalam screen text has been reviewed word by word, including shop insights and restock reasons. Bulbul reads answers aloud in Bengali, English, Gujarati, Hindi, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil and Telugu.

## Set it up

You need Python 3.12, [uv](https://docs.astral.sh/uv/), Node 22.18 or newer and npm. Browser checks also need a recent Chrome or Chromium.

1. Get the code.

   ```sh
   git clone https://github.com/VishApp/tinkili.git
   cd tinkili
   ```

2. Add your Sarvam key for voice. Copy `.env.example` to `.env` and set `SARVAM_API_KEY`. The `.env` file is ignored by git, and the key stays on the server. Without a key, manual controls and short typed commands still work.
3. Optionally, add Razorpay test keys as `RAZORPAY_TEST_KEY_ID` and `RAZORPAY_TEST_KEY_SECRET`. Only test keys are accepted. Without them, local development shows a clearly marked payment simulation.
4. Start the app. The script creates the Python environment, installs packages, prepares the language encoder and builds the web app on first run.

   ```sh
   ./ops/start.sh
   ```

5. Open [127.0.0.1:8185](http://127.0.0.1:8185/) and choose **Open counter** or **Shop groceries**.
6. Run the checks before changing code.

   ```sh
   ./ops/verify.sh
   ```

Set `REBUILD=1` to rebuild the web app after changing its source, or point `TINKILI_ENV_FILE` at a private dotenv file elsewhere. Restart after changing keys. The local server accepts loopback connections only. To try it on another phone, deploy it over HTTPS as described in [DEPLOY.md](DEPLOY.md). Chrome on Android can then **Install app**, which is optional. This project does not produce an APK.

## Find a product or add a photo

- Open [Shop groceries](https://tinkili-956161247619.asia-south1.run.app/#customer). Search for **milk** to compare prices and pickup availability. Each store has its own prices, inventory, basket, pickup orders and ledger. Nearby searches open a Google Maps option for real local listings. The four example shops have no verified location or rating.
- Say or type **2 milk and 1 bread** on the customer home screen. Review the quantities and compare complete baskets across stores. With opening stock, Daily Mart totals ₹94 and Lakshmi Stores totals ₹96. The app checks the chosen shop again and asks before replacing a saved basket. Adjusting quantities uses the open catalogues. Only **Send order** places a request.
- The first visit shows **Everyday picks**. After a completed pickup, **Buy again** can offer that basket at current prices while the full list is in stock. The shop images illustrate the four example businesses. Each shopper can save favourites in the browser. A private invite remains limited to its shop.
- Open **Open counter → Stock → New item**, or choose an existing item and **Edit**. Choose **Take photo** or **Choose file**, compare **Original** and **Improve lighting**, then choose **Review changes**. Check the photo, price and stock before confirming. You can replace or remove the photo later.
- The browser prepares one JPEG up to 1280 pixels per side and 700 KiB. Lighting correction runs locally. The server decodes, re-encodes and removes metadata. Only the shop can attach an upload. An invited shopper can retrieve only a currently attached image in the authorized store. Pending uploads expire after one hour. Images for the initial groceries are AI-generated catalogue illustrations and are replaced by the merchant's actual photos.
- Use the globe to set the screen and speech languages independently. Speech defaults to automatic detection. With the screen set to English, speak in Malayalam or Hindi to get an English review. Spoken and typed changes still require confirmation.

## Try an order with two browsers

1. In **Lakshmi Stores**, open the [shopkeeper inbox](https://tinkili-956161247619.asia-south1.run.app/#orders), choose **Connect customer**. Scan its QR code on a second phone or paste the private link into another browser or an incognito window. The link works once, for ten minutes. Use a fresh link for each additional customer. Two people opening the public home page separately start in different shops.
2. The customer can tap **Add**, type **2 milk and 1 bread** or tap the microphone and say it. Check the ₹96 basket, choose **Review pickup** and **Send order**.
3. The shopkeeper accepts the order in **Orders**. This reserves two milk packs and one loaf. On the customer's phone select **Pay ₹96 · Razorpay test**, then **Netbanking**, a bank and **Success** on the test bank page. Enter test details in Razorpay if asked. No money moves.
4. After verification, the shopkeeper selects **Start packing** and **Mark ready**. Enter the four-digit PIN from the customer's screen at handover. **Complete pickup** records the sale exactly once. In a fresh shop, **Today** now shows ₹96 revenue and ₹17 gross profit.
5. If checkout was interrupted, choose **Check payment** before paying again. The server checks the saved Razorpay order. The hold lasts 15 minutes from opening checkout. **Cancel order** checks for payment before releasing the items. If a payment was captured, use **Cancel and refund** before packing begins. A pending payment or refund keeps stock reserved. The order screen checks expired holds automatically.

On one device, tap the Tinkili logo to return home. The counter opens the last selected store on **Home**. Tap the microphone or choose **Or type here…**. Bill, Stock, Today and Orders also work manually and keep the smaller microphone at the top. Open **Today → Credit** for the ledger. To change it, tap the shop name above the microphone. An invited browser has customer access only. It sees catalogue prices, pickup availability and its own orders. Each order belongs to its original browser identity. To reconnect, use a new invite in the same browser profile. Clearing site data loses that identity. Use **History → Reset shop data** between unrelated demonstrations after finishing any active paid pickups and payment checks.

## Ask about the shop

- Ask “How many orders were packed today?” to count orders marked ready, including ones already picked up. “What's ready now?” counts only orders still waiting for pickup. Older orders without a reliable packing date are flagged. The shop tracks pickups, so it cannot verify delivery to a home.
- Tap the microphone and ask “Today how many packets of milk have we sold?” The counter counts units on confirmed bills and completed pickups. Reservations and cancelled orders do not count. Ask “What about last week?” while the answer is open to see the same item over the last seven days, including today. Tap a bar to inspect the date and value.
- Ask “How much should I restock for the next 30 days?” The estimate projects recorded sales on full in-stock days over the previous 30 days and deducts available units. It excludes today from the historical rate. Missing history stays unknown. Check expiry dates and buy perishables in stages. No stock entry or purchase follows from asking.
- Ask “How can I improve sales?” to check recorded demand, low stock and slow sellers. The suggestions depend on what the shop has recorded.
- Ask “ഇന്ന് എന്തൊക്കെയുണ്ട് സ്റ്റോക്കിൽ? നമ്മൾ എന്താണ് റീഫിൽ ചെയ്യേണ്ടത്?” for current stock and what to buy together. Use the 2, 7 or 30 day controls to change the estimate. Follow up with “What about milk?” to focus the table on one product.
- Try “What is the average bill this week?”, “How did sales compare to yesterday?” or “How much is my stock worth?” The last question uses selling prices and excludes reserved or expired units.
- Tap the microphone once and speak. Pause to send or tap **Done**. Recording stops after 30 seconds at most. The microphone stays off until the next tap. Select the keyboard to type instead.
- Answers appear on screen. Tap **Listen** for an optional spoken summary in a supported language. Replaying the same open answer reuses its audio. A different speech language can require translation when preparing the answer.
- Ask “Who owes me money?” and then “What was their name?” The counter keeps up to four structured report references in this tab for 30 minutes, scoped by shop, bill and language preferences. Follow-ups read current records. This is limited context without a transcript archive.
- Try “നമ്മുടെ ഷോപ്പിൽ നിന്ന് ആരെങ്കിലും ക്രെഡിറ്റ് അല്ലെങ്കിൽ കടങ്ങൾ വാങ്ങിച്ചായിരുന്നോ?” to see current customer debts. Tap **Listen** to hear Aparna read the count. Names and individual amounts stay on screen. Supplier dues, pending requests and sales on credit during a period are separate questions.
- Say “Can you help me add a new item?” and give the name, selling price, opening quantity and unit as prompted. You can combine details such as “₹42 a packet, 10 packets”. Use **Edit** to check the form or add a photo. Only **Confirm** updates the stock.
- Say “Milk arrived”, then “five packets”. Check the change in available stock. To correct the delivery, say “actually seven packets” before confirming. A delivery leaves an open bill alone. Receive one product at a time.
- Say “Received five milk from Ravi”. Give the amount paid, say “unpaid” or “paid in full”, then check the supplier balance. A stock-only receipt leaves payment unrecorded.
- In **Shop groceries**, ask “Do you have milk buns?” or “How much for two milk packets?” to search. Enter “2 milk and 1 bread” to compare baskets. Repeating items already in the basket opens a review. Sending the order is a separate step.
- In **My orders** or **Pickup orders**, use the counts to filter orders. Tap a summary to see item quantities, prices and pickup progress. Payment and pickup controls remain accessible when collapsed.

## Try a complete shift

1. Choose **Open counter** in a fresh session. The sample shop has nine milk packs and recorded 84 sales of milk packs over seven full days. Open **Stock → Stock check** and tap **Why 15?** to see the arithmetic. Choose **Keep list updated** and confirm.
2. Say or type **Asha took 2 milk and 1 bread. ₹60 by UPI, rest on credit.** Check the names, quantities, price and payment before tapping **Confirm**. No bank transfer takes place.
3. Open **Stock** to see seven milk packs and five loaves. The watched buy list now calls for 17 packs. **Today → Credit** shows Asha owes ₹176, including her previous ₹140. **Today** shows one ₹96 sale and ₹17 gross profit. Ask “Can you brief me about today's sales?” from Stock or Bill. The counter displays the figures. Tap **Listen** for a short summary.
4. Say **Asha paid ₹60 by UPI**. Confirm and see ₹116 remaining. This collection adds no sales revenue. Open **History** to review or undo the latest change.
5. For a second customer, edit the bill and choose **Next customer**. Reopen a waiting bill to resume it. A late transcript stays with its original bill.
6. Open **History → Reset shop data** for a fresh demonstration. Each demo expires after 24 hours.

| Task | Try it |
|---|---|
| Check a price or count | “Milk price” or “How many eggs are left?” |
| Correct an active bill | “Make that 3 milk” |
| Create or update stock | Stock → New item or choose an item → Edit. Enter unit, selling price, cost, aliases, barcode, shelf, count and expiry as needed. |
| Receive a delivery | “Received 12 blue milk” or “Received 5 milk from Ravi at ₹25 each, paid ₹50”. Use Receive stock for the batch expiry. |
| Check today’s sales | “How many packets of milk did we sell today?” counts completed sales. “What was my average bill this week?” uses the recorded bills. |
| Count, replenish or buy | “Set stock of milk to 5” replaces the count. “Add 5 milk to stock” increases it. “Add 5 milk to the buy list” changes only the list. |
| Track a request | “Asha asked for ₹140 credit” records an enquiry. A confirmed credit sale creates debt. |
| Review buying decisions | “What should I buy tomorrow?” or “What isn't moving?” |
| Compare activity | Today → 7 days or 30 days. Missing items records unfilled requests by pack. |

## Bring customers back when a pack arrives

The sample shop has six 500ml bottles of coconut oil. Five requests for the 1L pack went unfilled in the past week. The counts reflect requests, which can include repeat visits by one person.

1. Open **Today → Missing items**. Tap **Add this pack** under Coconut oil 1L. Enter ₹210 selling price, ₹180 cost and four units. Review and confirm. The 500ml stock stays separate.
2. Say or type **What can I share?** or tap the stock update on Home. In **Missing items**, choose **Share stock update**. The phone shows the exact product and price, followed by an invitation to reply. English and Hinglish use local wording. With a Sarvam key, select Malayalam or another language to translate the invitation. Only that fixed invitation goes to Translate.
3. Review the message. The owner can use **Share** where the phone supports it or **Copy message** for a WhatsApp Status or a customer who asked. Tinkili has no access to contacts, replies or delivery receipts. It never sends automatically. For a demo, skip external sharing and simulate the owner’s acknowledgement with **I shared this → Confirm**. This creates no sale or reservation.
4. When someone buys because of the update, open **Missing items → Record pickup**. Confirm one bottle by UPI. This is a new bill, so skip the step for an order already billed. Today now shows ₹210 in sales, including one ₹210 pickup, ₹30 gross profit and three 1L bottles left in Stock. Try **Show pickup sales this week** or undo the transaction in History.

A request matches an exact catalogue name or a saved identifier, including an owner-entered alias. An offer closes after seven calendar days, when the item sells out or expires, or when the pack identity or price changes. The pickup total comes from purchases explicitly linked by the owner. To measure incremental sales, a real pilot would need to compare similar restocks with and without an update.

## Repository layout

The [public API](app/main.py) serves the [web app](web/src/main.tsx). The [private Studio API](app/studio.py) has a [separate web entry point](web/src/studio/studio.tsx).

| Area | Server | Web |
| --- | --- | --- |
| Bills, stock, credit and shop records | [Shop rules and transactions](app/shop/) | [Shopkeeper counter](web/src/counter/) |
| Store search and shopping | [Basket and availability](app/orders/basket.py) | [Customer storefront](web/src/customer/) |
| Pickup and payment | [Orders](app/orders/) | [Order controls shared by both screens](web/src/orders/) |
| Voice and typed questions | [Routing, language and Sarvam clients](app/assistant/) | [Microphone, languages and common UI](web/src/shared/) |
| Sales, balances and restocking | [Reports](app/reports/) | [Counter charts](web/src/counter/ReportVisual.tsx) |
| Access, storage and usage | [Platform services](app/platform/) | [Studio](web/src/studio/) |

For example, [order questions](app/orders/questions.py) distinguish a current queue from a count over time. [Metrics](app/orders/metrics.py) count events recorded during [order transitions](app/orders/lifecycle.py). The [report](app/orders/reports.py) formats the answer for the counter. Keep those calculations independent of HTTP handlers so a spoken question and a typed question use the same rules.

Add server tests in [tests](tests/) and browser or JavaScript tests in [web/tests](web/tests/). Run [the local checks](ops/verify.sh) with `./ops/verify.sh`. Run `python ops/release.py` without arguments to check the Cloud Run upload list without deploying.

## What happens to an order

- The phone captures one utterance, trims quiet edges, stops after a pause or at 30 seconds and sends mono PCM. A user can stop or cancel early. No background microphone, speaker identification or audio archive.
- Saaras v4 transcribes a single utterance. With a Sarvam key, new counter requests use multilingual retrieval and Sarvam 105B to propose a structured report or operation. Exact confirmed wording and certain guided follow-ups run locally. A separate offline parser supports local testing without a key. Translation and optional spoken replies can incur additional calls.
- The server resolves exact items and roles, rejects ambiguous quantities, calculates in integer paise, and previews the result on a copy of the ledger. A question returns immediately. A change requires a deliberate **Confirm** tap. A bare “yes” cannot post a sale.
- Only the last review for this signed-in shop is valid. A token expires after ten minutes or an India date change. A transaction rechecks the revision and applies the change once. Retrying a token after a lost response returns current state. Undo restores affected tables and preserves the previous receipt’s undone status.
- Each sale uses the earliest unexpired batch first, including batches dated today. Unknown purchase costs make gross profit partial. Existing receipts retain their original costs. Stock estimates depend on everything the shopkeeper actually records.

## How Tinkili learns wording

Try “Can you add 2 extra bread B1 to the stock?” in an isolated counter. Review the product, location and quantity. If you confirm the delivery, the same wording with “five” uses the new quantity and current inventory. In a fresh sample shop the first review shows 6 → 8 and the next shows 8 → 13. Cancelling the second review leaves 8 loaves.

- **Retrieval.** The pinned multilingual MiniLM encoder produces 384-dimensional embeddings. The server reuses a private sqlite-vec index keyed by the authorized catalogue snapshot and encoder revision. It merges nearest entries with label matches. A cold catalogue must be encoded first. A shortlist can miss the right product. The counter can expand results with co-purchased items from this shop. The buyer path uses public catalogue fields. The model proposes an action and the server validates it against current data. There is no separate hosted vector service.
- **Confirmation.** A confirmed single-item delivery, simple counter sale or buying-list entry can teach a pattern. The shopper flow teaches one only when the buyer submits a matching order. A signed proof expires after ten minutes and binds the buyer, store, product, unit and quantity. A search, price quote, discarded draft or corrected delivery cannot teach the original interpretation. Undo removes wording learned from the reversed counter transaction.
- **Storage.** The private shop snapshot in Firestore (SQLite locally) keeps a keyed fingerprint, intent and expiry under `phrases`. The fingerprint covers the user, role, language, counter or shopping context, product identity and wording with a variable quantity. A directory comparison uses the buyer’s directory context and the selected shop stores the approved entry. Linked shoppers and individual stores have separate scopes. No audio, raw phrase, amount, past answer or quantity goes into this memory.
- **Reuse.** Exact confirmed wording can skip interpretation. Eligible confirmed counter operations also update a small nearest-centroid classifier for deliveries, sales and buying lists. Up to 24 quantized examples per identity are stored under `intentModels` for up to 30 days, with at most eight identities per shop. Changed wording can supply a hint to the language model. Low similarity or a close tie suppresses it. The base models stay frozen. Similarity never authorizes a transaction.
- **Cost.** A remembered interpretation skips the large model. Microphone transcription, translation and optional playback can still incur usage. In Studio, check the event route and provider calls for the turn. The opt-in browser test `node web/tests/confirmed-wording.mjs http://127.0.0.1:8000` requires an isolated local database and a working Sarvam key. It confirms a test receipt and submits a test pickup request.

### Report questions

The online interpreter uses recent structured references and approved mappings for eligible questions. A rejected operation can ask for clarification. The interpreter can still misunderstand a request or its payment method. Report values are calculated from the current shop snapshot. Changing the wording can still require another model call or clarification.

**Remember this question** approves the calculation for the same normalized wording in this shop. An operator can review a pending selection under the shop in private Studio. Pending suggestions never decide future answers. Only the selection and a keyed fingerprint are retained. After a new bill or stock change, asking again recomputes the figures. Approved mappings last up to 30 days with a limit of 50 entries per shop. A temporary demo shop remains accessible only for its own lifetime.

New wording for supported calculations needs no deployment. A new calculation, missing data source or new kind of display needs code. Exact names, pack sizes and money changes still require the usual checks. This memory cannot approve a bill or change stock.

## What the assistant watches

The restock planner compares weekday and exponentially smoothed demand against the historical mean using complete in-stock days. It retains the mean when history is sparse or validation gains are weak. It subtracts available stock from the estimated target, with a minimum purchase of zero. Short histories, promotions and changing demand can produce errors. The plan never sends a supplier order.

Insights flag items with at most two sales units over 14 complete in-stock days, expired batches or ones due within three days, unpaid balances due and at least three recorded requests within seven days. Reports cover the current India day or rolling 7/30 calendar days including today. Slow sellers in these reports have at most one unit per seven days at the selected period’s scale. New and unavailable items are excluded. Sales, old collections and supplier payments are separate.

## Data boundaries and current limits

- [Private Studio](DEPLOY.md#private-studio) shows authenticated shop API activity, provider usage, estimated cost, graph coverage and active training examples. The API health view pages through up to 30 days of events. It excludes pre-authentication failures. Usage estimates reconcile reservations with reported tokens, submitted characters or audio duration. They do not represent a provider invoice.
- For guided products and deliveries, the server supplies fields, input types, limits and facts to a bounded form renderer. Orders open for review. Acceptance, checkout, PINs, photos and final confirmation still require the screen.
- On-device speech recognition is a localhost-only experiment. Native Chrome tests failed to return text. Hosted voice uses Saaras.
- Each cloud judge signs in anonymously and gets fictional records. Owner sign-in is disabled in the hosted demo. An operator can configure separate empty owner ledgers for verified Google accounts on an allowlist. Online ordering is restricted to sample shops.
- API and audio responses stay outside the service-worker cache. The tab stores unfinished bills and interrupted confirmations by shop. The display and speech preferences persist independently in the browser. A previously loaded shell can reopen without a network connection in the same tab. Offline notes require manual review after reconnecting and never submit themselves. Saving, fetching balances and first opening a shop need a connection.
- All 23 language selections include core labels, sample order shortcuts and a Sarvam input route. Some forms and messages remain in English. A localized review can expand the English original. Use a fluent speaker before relying on a new language. Bulbul v4 Flash uses the same Aparna speaker for short answers in Bengali, English, Gujarati, Hindi, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil and Telugu. With automatic speech detection, replies follow the display language. An explicit speech selection sets the microphone hint and spoken reply independently of the display. Unsupported speech or a failed translation leaves the answer on screen without switching to English audio. Playback is optional. Replaying the same open answer uses its audio buffer. Capture is limited to 30 seconds.
- The counter accepts measured quantities to three decimal places for weight and volume. Pickup and buying lists still require whole units. Each store has one independent counter. A shop supports up to 20 connected guest identities and 40 retained pickup orders. Guests share stock, never private ledgers. Orders use reservations and test payments. Only Razorpay Test refunds are supported before packing. Real settlement, tax invoicing, delivery logistics and voice authentication are outside this demonstration. Use pack variants for customer pickup.
- The shop stores 100 recent actions and shows up to 60. Photos and reporting aggregates are separate. Above 950 KiB, the store splits large collections into compressed documents and commits them atomically. A snapshot can hold up to 48 MiB of JSON, subject to a 7 MiB compressed collection limit and 100 fragments. The server rejects incomplete reads and oversized writes. Long-running shops still need archival storage and backups.
- Before a real pilot, finish the [staging checks](DEPLOY.md). The synthetic sample demonstrates software behavior. It cannot establish field accuracy or willingness to pay.
