# Tinkili release plan

Serve a mobile PWA with a shopkeeper counter and a customer pickup storefront. Keep public judges in individual synthetic shops. A Google account on the owner list starts with an empty, private ledger.

1. **Shop records and decisions.** Seed dated sample activity. Review a mixed-payment order, confirm once, check stock by batch, total, gross profit, debt and a watched shopping list. Exercise failures, concurrent saves, corrections, expiry, undo and isolation.
2. **Counter and language.** Use one microphone and typing surface everywhere. Keep parked customers and edits separate. Validate local commands and Sarvam proposals with the same rules. Exercise mobile and desktop checkout, stock, credit, reports, language switching, offline behavior and failed access.
3. **Customer pickup.** Derive a catalogue from available stock. Test voice and typed baskets, one-use invites, separate customer identities, acceptance, stock reservations, test payment verification, lost callbacks, packing, PIN handover and a single sale.
4. **Release.** Verify local persistence and a Firestore emulator, budget enforcement, cloud configuration, locked dependencies, static assets and container. Keep secrets outside the source. Record exactly which live and hardware checks still need a staging environment.

The judge deployment is live. See [verification](VERIFICATION.md) for evidence and open field checks.
