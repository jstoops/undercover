# Risk and compliance

Answers to three questions about the UnderCover Agent, from the code and UnderCover's documents as they stood on December 28, 2026. The recommendations are not built or agreed yet. This is not legal advice: UnderCover's legal and compliance people should confirm what the law requires.

| Question | Short answer | Biggest gap |
|---|---|---|
| 1. How is customers' data protected? | Contact details are never sent to the LLM provider, but names and medical details are | No privacy limits on which provider gets the data |
| 2. What needs a person's approval? | Payouts over $1,000 and changes to the agent | Declines and smaller payouts have no check by a person |
| 3. Who is accountable for a wrong claim? | UnderCover, never the agent or its model | No named owner, and no way to correct a decision |

## 1. How is customers' data protected when the agent sends it to an LLM provider?

**Mostly by sending less of it.** Contact details never reach the provider. Everything else on a claim can, with no masking and no privacy limits on which provider handles it.

### What protects it

- **Contact details stay out of the database.** Seeding drops each customer's email, phone, date of birth and address, because the `customers` table has no columns for them (`backend/tables.py`).
- **The agent sees only what its tools return.** It has seven fixed tools (`agent/tools.py`), with no SQL, file or web access. They aren't limited to the claim being worked: `get_customer` accepts any customer's id.
- **Calls are encrypted in transit,** over HTTPS to OpenRouter.

### What is sent

Each call goes to OpenRouter, which passes it to a model provider.

- **The claim agent** sends what it reads: the customer's name, travelers, trip, story, documents in full and earlier claims. On CLM-1003 that includes the patient's name, age, diagnosis and treatment.
- **The judge and the improver** send the agent's and the handlers' reasons, which can repeat personal details. The improver also sends claim summaries.

### Gaps

- **It appears to break our own manual.** Section 11 of the claims manual says not to copy customer data into systems outside the claims platform, and that nothing sent to a supplier or another third party may include medical details. It makes no exception for an LLM provider.
- **No privacy rules for providers.** `make_model` in `agent/harness.py` only skips Wafer, for a reason unrelated to privacy. OpenRouter's `data_collection` setting defaults to `allow`, which permits providers that keep data and may train on it. The OpenRouter account may have stricter settings, which the code doesn't show.
- **No masking** of names or identifiers in stories and documents.
- **Copies elsewhere.** Langfuse gets the prompts and replies when its keys are set. Supabase keeps the agent's steps and saved conversations.
- **Open reads.** The backend's read operations, which return the same data, need no sign-in.

### Recommendations

1. Settle the conflict with section 11 before any real claim is sent: change the manual, or what the agent sends.
2. Add `"data_collection": "deny"` and `"zdr": True` to the provider settings in `make_model`. Choose "ZDR only" in the OpenRouter account's privacy settings too, which also covers the judge. Then check that the models we use still have a provider that qualifies.
3. Replace names with placeholders before a model call, and mask what goes to Langfuse.
4. Require sign-in for reads.
5. Agree contracts with OpenRouter, the model providers and Langfuse, and how long each copy is kept.

Sources: OpenRouter on [provider routing](https://openrouter.ai/docs/guides/routing/provider-selection) and [zero data retention](https://openrouter.ai/blog/insights/zero-data-retention/).

## 2. Which of the agent's actions need a person's approval?

**Two: paying a claim over the approval limit, and changing how the agent works.** Both need a senior handler, who today is only Dana Whitfield. The limit is $1,000 unless a senior handler changes it.

| Action | Approval by a person |
|---|---|
| Approve and pay up to and including the limit | None |
| Approve over the limit | None to record the decision. A senior handler must sign off before it is paid |
| Decline a claim, whatever the amount claimed | None |
| Refer a claim | None. A referral asks for a person's judgment |
| Use a new version of its instructions, model or effort | A senior handler |
| Use a new version of the improver's recipe | A senior handler |
| Keep a tested version or roll it back | None. Our rule decides, from the test scores |

People also start the work. On the dashboard, any signed-in handler can start a dispatch or an evaluation. Only a senior handler can start or stop an improvement round, or change the settings.

### How it is enforced

- **In the backend, not by the agent's instructions.** `pay_claim` refuses a payout over the limit until a sign-off is recorded, and refuses any amount but the approved payout.
- **By who is signed in.** `sign_off_claim` takes the handler from their sign-in token and refuses one whose role doesn't cover it.
- **On the text the handler saw.** An approved proposal becomes a version exactly as it was shown.

### Gaps

- **Nobody checks a decline.** A wrong decline of a large claim gets no review, though it can harm a customer more than a small overpayment.
- **Nobody checks payouts up to the limit,** and there is no cap on their total in a dispatch.
- **Some internal operations need no sign-in.** `decide_proposal` in the backend takes the handler's id from the request, and the agent's service checks nobody. Anyone who can reach them could answer a proposal as Dana. The payment sign-off doesn't have this gap.
- **One senior handler** is a single point of failure, and can raise the limit alone.

### Recommendations

1. Have a handler review a sample of declines and of payouts up to the limit, and every decline above an amount UnderCover chooses.
2. Require sign-in between the services before the platform is reachable from outside one machine.
3. Name a second senior handler, and ask for two people to change the approval limit.

## 3. Who is accountable when the agent gets a claim wrong?

**UnderCover is.** The policy is its contract with the customer, and it chose to let the agent decide. The agent, its model and their suppliers don't take that over: a supplier may owe UnderCover something under its contract, but UnderCover still answers to the customer.

**UnderCover's documents don't name a person who is accountable.** We propose the roles below, for UnderCover to confirm.

| Role | Proposed responsibility |
|---|---|
| Head of claims operations | Accountable for every decision the agent makes, for letting it decide, and for putting mistakes right |
| Senior handler who signs off a payout | The check of that decision and its calculation, as section 3 of the manual says |
| Senior handler who approves a version | That approval, on the evidence they were shown |
| Handler who starts a dispatch | Starting it, not each decision in it |
| The team that builds and runs the platform | That it works as specified: the rules hold, the records are kept and known faults are reported |

A sign-off doesn't move accountability for the whole system to the handler who gave it. For a payout up to the limit or a decline, no handler has seen the decision, so it rests with the head of claims operations.

### Mistakes will happen

In the improvement rounds on December 28, 2026, version 1 matched our handlers' decision and payout on 84% of the held-out claims, at low reasoning effort. It now starts at none, which those scores don't cover. In an earlier evaluation, three of its five misses were claims a handler would have referred.

### What the records show

- **Each decision:** the outcome, payout, reason, policy section, limit and time, with the agent's steps, including what it read.
- **Each sign-off, proposal answer and settings change:** who made it and when.
- **Each dispatch:** the version, model and effort it used, and its claims.

### Gaps

- **A wrong decision can't be corrected.** A decision is final, and the platform has no way to reopen a claim, recover a payment or record a complaint.
- **The records fall short of the manual.** Sections 13 and 14 ask each decision record to hold the calculation, who or what made the decision, and the manual's version. The decision record has no field for any of them, though the reason and the steps may show the calculation.
- **Some starts aren't traceable.** A dispatch doesn't record who started it. A claim run by name from the command line has no run, so its version isn't linked to the claim.
- **Reseeding erases the history.** `npm run seed` drops every table, including decisions, sign-offs and payments.

### Recommendations

1. Name the accountable person in writing before the agent decides real claims.
2. Agree what happens when a claim is wrong: who the customer contacts, who reviews it, how it is corrected and paid, and when the agent is paused.
3. Let a senior handler correct a decision, keeping the original and the reason.
4. Add the missing facts to the decision record, and who started each dispatch.
5. Look for the cause of each mistake, and for other claims it affected.
6. Block reseeding on any database that holds real claims.
