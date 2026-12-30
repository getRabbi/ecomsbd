# Questions for EPS (the operator sends them, when they choose to)

Nobody has contacted EPS from this project. These are the points the sandbox session of 2026-12-31
left open. Leave out every value, name and number of ours.

> We use the hosted checkout from the V4 (sandbox) and V5 (live) guides, for a web shop, with one
> payment per checkout. Could you confirm:
>
> 1. The status check says `Cancel` for a payment nobody has touched yet, and also after the buyer
>    cancels. Can such a payment, or one with `Fail`, still become `Success`, and for how long?
> 2. On which host does the live checkout page run: `pg.eps.com.bd`? Can it change?
> 3. How long can a buyer pay on one checkout link?
> 4. What are the smallest and the largest amounts for one payment?
> 5. The token's `expireDate` is the time it was given, in Bangladesh time. How long may we use one?
> 6. Must our server call the live system from a registered IP address?
> 7. Is our store set up for BDT only?
> 8. If the same `merchantTransactionId` is sent twice, is the second one refused?
> 9. After a full refund in the dashboard, what does the status check return for that payment?
> 10. Can a customer agree once to be charged again later without paying on the page each time (a saved
>     wallet or card token, or a recurring payment)? If yes: for which methods, which API, how is the
>     agreement ended, and what does the merchant have to sign?

How ecomsbd behaves until each is answered: `CONTRACT.md`, "Open questions".
