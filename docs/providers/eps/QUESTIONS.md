# Questions for EPS (the operator sends them, when they choose to)

Nobody has contacted EPS from this project. The sandbox session answers some of these by itself;
send only what is still open after it. Leave out every value, name and number of ours.

> We use the hosted checkout from the V4 (sandbox) and V5 (live) guides, for a web shop, with one
> payment per checkout. Could you confirm:
>
> 1. Which words can `Status` hold besides `Success`? Which of them are final?
> 2. When you send the buyer to our success, fail or cancel address: is it GET or POST, and what are
>    the exact names of the fields you add?
> 3. On which hosts do the sandbox and the live checkout pages run? Can they change?
> 4. How long can a buyer pay on one checkout link? Can a payment still succeed after that?
> 5. What are the smallest and the largest amounts for one payment?
> 6. In which time zone is `expireDate` of the token?
> 7. Must our server call you from a registered IP address?
> 8. Which `transactionTypeId` is right for a website: 1 as in the table, or 10 as in the samples? Is
>    `merchantId` required in `InitializeEPS`?
> 9. Is our store set up for BDT only?
> 10. If the same `merchantTransactionId` is sent twice, is the second one refused?
> 11. After a full refund in the dashboard, what does the status check return for that payment?
> 12. Can a customer agree once to be charged again later without paying on the page each time (a saved
>     wallet or card token, or a recurring payment)? If yes: for which methods, which API, how is the
>     agreement ended, and what does the merchant have to sign?

How ecomsbd behaves until each is answered: `CONTRACT.md`, "Open questions".
