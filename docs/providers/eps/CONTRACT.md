# EPS (Easy Payment System): hosted checkout contract

What ecomsbd relies on when a shop pays on EPS's hosted page, in our own words. Three kinds of
statement are kept apart: **documented** (a page says so), **observed** (a sandbox call showed it)
and **open** (nobody has shown it yet). Code may only rest on the first two; an open point is
handled so that the wrong guess cannot grant or lose anything.

No key, hash, token, link or person from the documents is copied here, and none may be added.

## Sources

| Short name | Document | Pages used |
|---|---|---|
| V4 | EPS Sandbox Merchant API Integration Guide_V4.docx.pdf | 2–7 |
| V5 | EPS Merchant API Integration Guide_V5.docx.pdf (live) | 2–8 |
| Collection | Sand Box Payment Gateway For Merchant .postman_collection.json | requests only, no scripts, no saved responses |

The PDFs carry a version in the title and no date, inside or in their metadata. They were read on
2026-12-30. The operator keeps them (`EPS_FILES`); they are not in this repository.

## Documented

| Point | What the documents say | Where |
|---|---|---|
| Origins | Sandbox `https://sandboxpgapi.eps.com.bd`, live `https://pgapi.eps.com.bd` | Collection; V5 |
| Signature | Header `x-hash`: HMAC-SHA512 of one identifier, keyed with the UTF-8 text of the hash key, sent as standard Base64 | V4 p.2, V5 p.2 |
| Token | `POST /v1/Auth/GetToken`, JSON `userName` and `password`; `x-hash` signs `userName`. Answer: `token`, `expireDate`, `errorMessage`, `errorCode` | V4/V5 p.2–3 |
| Token life | `expireDate` is a local-looking time with fractions and **no timezone** | V4/V5 p.3 |
| Start | `POST /v1/EPSEngine/InitializeEPS` with `Authorization: Bearer` and `x-hash` of `merchantTransactionId` | V4/V5 p.3–6 |
| Required fields | merchantId, storeId, CustomerOrderId, merchantTransactionId, transactionTypeId, totalAmount, successUrl, failUrl, cancelUrl, customerName, customerEmail, customerAddress, customerCity, customerState, customerPostcode, customerCountry, customerPhone, productName | table, V4/V5 p.3–4 |
| Optional fields | customerAddress2, `shipment*`, `valueA`–`valueD`, shippingMethod, noOfItem, productProfile, productCategory | table, V4/V5 p.4 |
| Our number | merchantTransactionId is a string of at least 10 digits and never used twice | V4/V5 p.4–5 |
| Kind | transactionTypeId 1 web, 2 Android, 3 iOS | V4/V5 p.2 |
| Start answer | `TransactionId` (a UUID), `RedirectURL`, `ErrorMessage` (empty), `ErrorCode` (null), `FinancialEntityList` | V4/V5 p.6 |
| Return | EPS sends the buyer to our success, fail or cancel address "with return data in the query string" | V4/V5 p.5 |
| Verify | `GET /v1/EPSEngine/CheckMerchantTransactionStatus?merchantTransactionId=…`, `x-hash` signs the same value | V4 p.6–7, V5 p.7 |
| Verify by their number | V5 also takes `EPSTransactionId`, signed with that value. ecomsbd does not use it | V5 p.7 |
| Verify answer | `MerchantTransactionId`, `Status` (`Success`), `TotalAmount` as text with two decimals, `TransactionDate`, `TransactionType` (`Purchase`), `FinancialEntity`, `ErrorCode`, `ErrorMessage`, the customer, shipment and product fields sent, `ValueA`–`ValueD` | V4 p.7, V5 p.7–8 |
| Only in V5 | `EpsTransactionId`, `PaymentReferance` (their spelling) | V5 p.7–8 |

## Where the documents disagree with themselves

| Point | One place | Another place | What ecomsbd does (settled by the sandbox where the next section says so) |
|---|---|---|---|
| transactionTypeId | the table says 1 for web | both samples and the collection send 10 | sends 1; the sandbox takes it |
| merchantId | the table marks it required | both samples and the collection leave it out | sends it; the sandbox takes it |
| merchantTransactionId | the table spells it without an "i" | samples, collection and Verify spell it in full | uses the full spelling |
| Casing | the table and samples mix `CustomerAddress` with `customerName` | the collection is camelCase except `CustomerOrderId` and `ProductList` | follows the collection |
| totalAmount | "Decimal" in the table | a bare number in the samples | sends a JSON number with two decimals, never a float |
| Checkout page | the sandbox guide's sample link is on `pg.eps.com.bd`, which looks like the live page | nothing names a sandbox page | an exact host list per environment; anything else is refused |
| Signature example | the printed example gives a result | an offline check with the printed input did not reproduce it | the example is not used as a test; only a successful sandbox call counts |

## Observed in the sandbox

2026-12-31, with the operator's sandbox account: `eps_smoke` first, then ecomsbd itself (API, worker
loop and web of this branch) with EPS's own test page, which has the buttons Success, Fail and Cancel.

| Point | Seen |
|---|---|
| Signature, token, start, check | Accepted as built: the key's own text, one identifier signed, `merchantId` sent, `transactionTypeId` 1, the amount as a number with two decimals |
| Checkout page | `https://sandboxpg.eps.com.bd`, for every start. bKash, Nagad, Rocket and others, cards and internet banking are on it |
| Return | GET to our success, fail or cancel address. Fields in the address: `Status`, `MerchantTransactionId`, `EPSTransactionId`, `ErrorCode`, and `ErrorMessage` for the last two. Two of the names carry a stray space, so no name but our own number's is relied on |
| `Status` of the check | `Success` paid, `Fail` after Fail, `Cancel` after Cancel **and also for a payment nobody has touched yet**. So `Cancel` says nothing about the end of a payment |
| Paid answer | Our number, the exact amount, `EpsTransactionId` and `FinancialEntity` are there, although the V4 document leaves the first one out |
| Token | `expireDate` read as UTC is six hours ahead; read as Bangladesh time, and by the token's own content, it is the moment it was given. Read the careful way it is used once, so every call takes a new token. That worked every time |
| Address of our server | Calls from a home connection were accepted; nothing had to be registered for the sandbox |
| Our address | `http://localhost` was accepted as the return address |
| The live system, one unpaid payment the same day | Page host `pg.eps.com.bd`; calls from our servers accepted without registering an address; the check says `Initialize`, not `Cancel`, for a payment nobody has touched. Both are read as not settled |

## Open questions (safe handling in brackets)

1. What a `Cancel` or `Fail` can still turn into, and after how long. [Never treated as a refusal. The
   payment stays open and is asked about again until its window ends.]
2. Whether the live checkout host can change. [It was `pg.eps.com.bd` on 2026-12-31. Another host is
   refused: no page opens and nobody can pay.]
3. How long a checkout link and an unpaid transaction live. [A saved link is offered for 20 minutes.]
4. Smallest and largest amount. [EPS's own refusal ends the attempt; no limit is invented.]
5. Whether live calls will ever have to come from a known address. [Not on 2026-12-31. The start would
   fail before anything is opened.]
6. The currency. No field of the check names it; the test page says BDT. [ecomsbd charges taka only;
   the operator confirms the store is a BDT store before live. An answer that does name another
   currency goes to a person.]
7. Whether starting twice with one merchantTransactionId is refused. [ecomsbd never does it.]

## Rules ecomsbd adds

* A returning browser proves nothing. Only Verify does, and only with our exact number, `Success`
  and the exact amount.
* Start is never repeated on its own: after a timeout or a lost answer the payment is asked about
  with Verify instead.
* A 401 renews the token once, for Verify only.
* Redirects are not followed, certificates are checked, and no raw answer is stored or logged.
