# Decisions

**The route is ordered by aging bucket, then by amount.** A manager works the 90+ list before the
1-30 list whatever the amounts are; inside a bucket the biggest balance comes first. An earlier
version weighted days and money on one scale, which put a 40,000 invoice five days late above a 500
invoice ninety days late. The test in `tests/test_logic.py` pins the rule.

**Idempotency lives in the database, not in the phone.** The phone generates `client_uuid` once and
reuses it on every retry; `payments.client_uuid` is unique. A phone that loses its queue and re-sends
the same payment is answered with the row that already exists (`duplicate: true`) instead of writing
a second one. Nothing depends on the phone being well behaved.

**The payment and the balance move in one transaction.** Recording money in two statements without a
transaction is how a system ends up with a payment that does not exist on the invoice.

**Money is pounds with two decimals, rounded once per operation.** Integer cents were considered; the
amounts here are EGP with two decimals and the arithmetic is short, so the code rounds at the
boundary (`logic.money`) and the tests pin `0.1 + 0.2` and `1000.50 - 250.75`.

**A photo is a small image or it is refused.** A data URL is accepted only for jpeg, png or webp and
only under 300 KB, because the alternative is an API that stores arbitrary blobs from a phone.

**The shared admin-token write guard is off; the app has its own users.** The shared kit guard suits
a single-operator app. Tahsil has reps and a manager, so it enforces permissions per route, with
tests for each: a rep gets 403 on the summary and on the audit log.

**The app is a PWA, and the documentation says so.** A store binary would need a signing account, a
review cycle and a phone to test on; an installable web app runs today on any phone from a link,
which is what a client opening a portfolio link needs. The claim is "installable web app", never
"Play Store app".

**The status numbers are written by CI, never by hand.** `scripts/status_report.py` refuses to write a
file whose `passed + failed != total`, and the failed test names travel with the count.
