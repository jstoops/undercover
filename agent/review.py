"""What the claim agent is told when a handler sends its decision back.

It is code rather than instructions, so a new version from the improver can't drop it.
"""

from langchain_core.messages import HumanMessage

from agent import api

SENT_BACK = """\
{handler}, a senior claims handler, has sent back your decision on {claim_id} instead \
of signing it off.

You decided: {decision}, with a payout of ${payout:,.2f}, on {section}. Your reason: \
{reason}

Their note says what to look at again:

{note}

Treat the note as a senior handler's review of your decision. Check what it says \
against the policy wording and the claims manual, like everything else on the claim. \
Where they support it, work the decision out again and record the new one. Where the \
wording doesn't support what the note asks, refer the claim to a handler and \
give the reason."""


def latest_note(claim: api.Json) -> HumanMessage:
    """Return the message for the last time a claim was sent back.

    Its id says which time that was, so a thread can tell whether it has it.
    """
    sent = claim["sent_back"][-1]
    text = SENT_BACK.format(
        claim_id=claim["claim_id"], handler=sent["sent_back_by"], **sent
    )
    return HumanMessage(text, id=f"sent-back-{len(claim['sent_back'])}")
