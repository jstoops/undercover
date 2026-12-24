# The claims pilot

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our three claims handlers work through a queue of claims by hand. For each claim, a handler reads the customer's story and documents and checks them against the policy and our policy wording. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The pilot

We want an AI agent, the UnderCover Agent, to work the queue the way a handler does. For each claim it should:

- read the claim, the customer's policy and claim history, and the sections of the policy wording and the claims manual that the claim needs
- approve, decline or refer the claim
- work out the payout when it approves
- explain the decision in two or three sentences, along with the relevant section of the policy

Our goal is to handle claims straight through, as accurately as our handlers do.

## Working the queue

A dispatcher works the queue with a swarm of claim agents:

- A handler starts a dispatch from the queue page and chooses how many claim agents work at once, from 1 to 25. It works every claim in progress and every waiting claim, oldest submitted first, then finishes with a short summary. Only one dispatch or evaluation runs at a time. We can also run the agent on one named claim.
- Each claim goes to a fresh claim agent that works that one claim from a clean start and reports back in a line: the decision and payout, or what went wrong.
- One bad claim never stops the dispatch or leaves a claim stuck. A claim that fails before it is decided goes back in the queue and is tried once more in the same dispatch, and a claim that fails twice is left for a handler. When the model is busy, the agent waits and carries on, and that doesn't count as a failed try.
- It pays every claim it approves. When a payout needs a handler's sign-off, it stops there and keeps everything it has worked out. As soon as a handler signs off on the dashboard, it picks the claim up from where it stopped and pays it. If it isn't running at that moment, the next dispatch pays the claim. A claim is in progress until it is paid, and the payment records who signed off and when.
- If it is stopped partway, the dispatch shows as stopped, and the next one carries on with its claims from where they got to. That doesn't count as a failed try. When it is given one named claim, it carries on with that claim alone.

## Checking the agent

An evaluation works copies of claims our handlers have already decided, and scores the agent's answers against theirs. It uses the queue's 25 claims or the 25 held out, or just the five `tiny` ones in either set. The copies never show in the queue, and nobody signs them off.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- The latest dispatch: where each of its claims stands, what it has cost and how long it has taken. When it ends, how many claims were approved, declined and referred, the payouts waiting for sign-off, and any claims left for a handler or still in progress.
- The scoreboard: each evaluation with how often the agent's decision, and its decision and payout, match the handler's; what its mistakes would cost us; the share of claims handled straight through; and the cost and time per claim. Each claim's answer shows beside the handler's.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step, and the sections of the wording and the manual it read.
- The agent's instructions for working a claim, read only.

## Rules

- A payout over $1,000 needs a handler's sign-off. The agent can approve such a claim, but the payment waits until a handler signs off. The system must block the payment until then, even if the agent tries to pay.
- Decisions follow the policy wording and the claims manual. The wording is the contract with the customer and comes first. The manual says how we read the wording and covers what it leaves open, such as a third claim within 12 months, losses to wild animals and meals without receipts.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- No claim is ever decided or paid twice.
- Amounts are in US dollars.

## Our records

Everything is in `data/`, described in `data/README.md`: the claims queue, the policies, the customers, the plans, the handlers, the policy wording and the claims manual. The held-out claims in `data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- No sign-in. Everyone who uses the screens sees everything.
- No real payments.
- No messages to customers.