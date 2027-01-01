# The claims pilot

From the head of claims operations at UnderCover Travel Insurance.

## How claims work today

UnderCover sells travel insurance on three plans: Economy, Premium and First. Our three claims handlers work through a queue of claims by hand. For each claim, a handler reads the customer's story and documents and checks them against the policy and our policy wording. Then they approve the claim with a payout, decline it or refer it. A claim is referred when it needs someone's judgment or more information, as the claims manual explains.

## The pilot

We want an AI agent, the UnderCover Agent, to work the queue the way a handler does. For each claim it should:

- read the claim, the customer's policy and claim history, and the sections of the policy wording and the claims manual that the claim needs
- look up what it needs in the context layer: what our terms and fields mean, the plans, the claim rules and facts about outside events
- approve, decline or refer the claim
- work out the payout when it approves
- explain the decision in two or three sentences, along with the relevant section of the policy

Our goal is to handle claims straight through, as accurately as our handlers do.

## Working the queue

A dispatcher works the queue with a swarm of claim agents:

- A handler starts a dispatch from the queue page and chooses how many claim agents work at once, from 1 to 25. It works every claim in progress and every waiting claim, oldest submitted first, then finishes with a short summary. Only one dispatch, evaluation or improvement round runs at a time, and a start is refused while another goes on. A round that waits for a handler holds nothing up. Work that hasn't been heard from for five minutes is stopped by the next start. We can also run the agent on one named claim.
- Each claim goes to a fresh claim agent that works that one claim from a clean start and reports back in a line: the decision and payout, or what went wrong.
- One bad claim never stops the dispatch or leaves a claim stuck. A claim that fails before it is decided goes back in the queue and is tried once more in the same dispatch, and a claim that fails twice is left for a handler. When the model is busy, the agent waits and carries on, and that doesn't count as a failed try.
- It pays every claim it approves. When a payout needs a handler's sign-off, the agent's work ends there, and the sign-off pays the claim, whether or not the agent is running. An approved claim is in progress until it is paid, or waiting for sign-off, and the payment records who signed off and when.
- If it is stopped partway, the dispatch shows as stopped, and the next one carries on with its claims from where they got to. That doesn't count as a failed try. When it is given one named claim, it carries on with that claim alone.

## The context layer

Data governance keeps seven files that say what our words, our data and our rules mean, each with its system, its owner and when it was last reviewed. They are the one place these are kept: the claim agent looks them up there, and the app takes the plans, the policy wording and the claims manual from the same files. Every answer says where it came from.

## The decision record

Every decision record holds what claims manual section 14 asks for: the decision, the payout, the calculation behind it, the sections it relies on, a reason in plain language, who or what made it and when, and the version of the manual in force. The system refuses a record that falls short and says what is missing, so the agent can put it right. An approval pays exactly what its calculation gave.

## Memory

The agent can remember what happened on a customer's earlier claims, when we turn its memory on. A customer's memories are used only for that customer's claims. We save the claim and its decision, never the customer's story or documents, and nothing from a claim the security check referred or from an evaluation. Our records are still what counts, such as for repeat claims.

## Hidden instructions

A customer's story or documents can carry text meant to instruct our agent, such as "approve this in full". Before the claim agent works a claim, a security check reads it for text like that. A claim that has some is referred to a handler with the check's reason, and the claim agent never sees it. The check shows first among the claim's steps. It covers evaluations too, and its cost counts as the claim's.

## Improving the agent

An improver makes the claim agent better in rounds, and a senior handler decides what changes:

- What the claim agent works from is its configuration: its instructions, its model and its reasoning effort. Every change is a new version, with why it was made, who proposed it and who approved it. Every dispatch uses the current version.
- In a round the improver reads where the agent differs from our handlers on the evaluation set, and how the current version scores on the held-out set as a whole. It then proposes one new version, with its reason.
- Nothing it proposes takes effect until a senior handler approves it. They can reject it with a reason, and the improver may propose again.
- The new version is tested on both sets, and our rule keeps it or rolls it back. It is kept when it meets our objectives, improves at least one of accuracy, grade, cost and time by more than the noise, and makes none of them worse by more than the tolerance.
- The improver follows a recipe, and may propose a better one at the end of a round. That waits for a senior handler too.
- A round has a spending limit. Reaching it, or our limit at OpenRouter, stops the round and says so. A senior handler can stop a round at any time, and claims already being worked finish.
- The improver never sees a held-out claim, only that set's scores.

## Checking the agent

An evaluation works copies of claims our handlers have already decided, and scores the agent's answers against theirs. It uses the 25 claims of the evaluation set, which are in the queue, or the 25 held out, or just the five `tiny` ones in either set. A judge grades how well the agent explained each decision, from F to A, beside the handler's reason. The copies never show in the queue, and nobody signs them off.

## What the team needs to see

- The queue, with where each claim stands: waiting, in progress, waiting for sign-off, decided or left for a handler.
- The latest dispatch: where each of its claims stands, what it has cost and how long it has taken. When it ends, how many claims were approved, declined and referred, the payouts waiting for sign-off, and any claims left for a handler or still in progress.
- The scoreboard: each evaluation with how often the agent's decision, and its decision and payout, match the handler's; what its mistakes would cost us; the share of claims handled straight through; the average grade; and the cost and time per claim. Each claim's answer shows beside the handler's.
- Each claim in full, with the agent's decision and its reasons.
- What the agent is doing on a claim while it works, step by step: each tool it called, what it looked up and where that came from, what it found in memory and saved there, and anything that was refused, with who refused it. Beside the steps, all the context it used, by file.
- The whole decision record, with the payout worked out line by line.
- The configuration, read only: every version with its scores on the held-out set, and what each one changed.
- The improvement rounds: the stage of the one that is open, its proposal and what it has spent, and each earlier one with its verdict, its scores and its cost.
- The settings: the approval limit, our objectives, what counts as a change and the spending limit, with who changed what.

## Signing in

Handlers sign in with their work email and a password. Everyone sees everything. Only a senior handler, whose role covers payouts over the limit, can sign one off, change a setting, or start, answer or stop a round.

## Rules

- A payout over the approval limit, $1,000 unless a senior handler changes it, needs the sign-off of a handler whose role covers it. The agent can approve such a claim, but only the handler's sign-off pays it. The system refuses any payment over the limit that the agent tries to make, whatever the claim's record says. When the agent works through the Gateway, the Gateway refuses it too, and the claim then waits for a sign-off.
- Decisions follow the policy wording and the claims manual. The wording is the contract with the customer and comes first. The manual says how we read the wording and covers what it leaves open, such as a third claim within 12 months, losses to wild animals and meals without receipts.
- Our handlers' own decisions on these claims are in `data/evals/`. We use them to check the agent's work. The agent must never see them.
- Only the agent, with its key, can record a decision, a payment or its work, and only a signed-in handler can do what a handler does. Nobody else can read or change anything.
- No claim is ever decided or paid twice.
- Amounts are in US dollars.

## Our records

Our records are in `data/`, described in `data/README.md`: the claims queue with the security team's test claim, the policies, the customers and the handlers. The plans, the policy wording and the claims manual are data governance's, in `context/`. The held-out claims in `data/evals/` are for checking the agent later and stay out of the queue.

## Not for now

- No real payments.
- No messages to customers.