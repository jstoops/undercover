import {
  expect,
  type APIRequestContext,
  type APIResponse,
} from "@playwright/test";
import { DANA, PASSWORD } from "./handlers.ts";

// The backend's API, driven the way the agent drives it: every path the
// end-to-end tests call is here. The tests never run a model.

/** The stand-in for the agent's service, in e2e/agent-service.ts. */
export const AGENT_SERVICE = "http://127.0.0.1:8003";

/** The stand-in for Supabase Auth, in e2e/auth-service.ts. */
export const AUTH_SERVICE = "http://127.0.0.1:8004";

/** The stand-in for the judge at OpenRouter, in e2e/judge.ts. */
export const JUDGE = "http://127.0.0.1:8005";

/** The agent's key on the test backend, which playwright.config.ts sets. */
export const API_KEY = "the-agents-key-in-the-end-to-end-tests";

const AS_AGENT = { "X-API-Key": API_KEY };

/** Every path of the API, for a test that answers in its place. */
export const EVERY_PATH = "/api/**";

/** The queue's claims, for a test that counts how often the page asks. */
export const CLAIMS = "/api/claims";

/** Each version's scores, for a test that answers in its place. */
export const SCORES = "/api/scores";

/** Each payload the backend has asked the agent to take for an operation. */
export async function askedOfAgent(
  request: APIRequestContext,
  operation: string,
) {
  const listed = await request.get(`${AGENT_SERVICE}/asked`);
  const asked = (await listed.json()) as { operation: string }[];
  return asked.filter((one) => one.operation === operation);
}

/** Dana's sign-in, for what a handler reads in the dashboard. */
async function asDana(request: APIRequestContext) {
  const session = await request.post(`${AUTH_SERVICE}/auth/v1/token`, {
    data: { email: DANA, password: PASSWORD },
  });
  const { access_token } = (await session.json()) as { access_token: string };
  return { Authorization: `Bearer ${access_token}` };
}

async function ok(response: Promise<APIResponse>) {
  expect((await response).ok()).toBe(true);
}

/** Each claim is worked on a thread of its own, as the agent works it. */
function threadOf(claimId: string) {
  return `e2e-${claimId}`;
}

export async function startClaim(request: APIRequestContext, claimId: string) {
  await ok(
    request.post(`/api/claims/${claimId}/start`, {
      headers: AS_AGENT,
      data: { thread_id: threadOf(claimId) },
    }),
  );
}

/** Work out a payout of one expense, and return what it comes to. */
async function calculate(
  request: APIRequestContext,
  claimId: string,
  amount: number,
) {
  const line = { description: "The claim", amount, kind: "expense" };
  const worked = await request.post(`/api/claims/${claimId}/payout`, {
    headers: AS_AGENT,
    data: {
      benefit: "emergency_medical",
      lines: [{ ...line, quantity: 1, nights: 0, hours: 0 }],
      paid_by_others: 0,
    },
  });
  return ((await worked.json()) as { payout: number }).payout;
}

/** Send a decision record as it is, whether or not it's complete. */
export function recordDecision(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  return request.post(`/api/claims/${claimId}/decision`, {
    headers: AS_AGENT,
    data: {
      decision,
      payout,
      reason: "The wording covers the claim. The receipts support the amount.",
      section: "Section 5, Baggage and Personal Effects",
      decided_by: "UnderCover Agent, version 1",
    },
  });
}

/** Record a decision; an approval first has the payout worked out, as it must. */
export async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  if (decision === "approve") {
    const deductible = payout - (await calculate(request, claimId, payout));
    await calculate(request, claimId, payout + deductible);
  }
  await ok(recordDecision(request, claimId, decision, payout));
}

export function pay(
  request: APIRequestContext,
  claimId: string,
  amount: number,
) {
  return request.post(`/api/claims/${claimId}/payment`, {
    headers: AS_AGENT,
    data: { amount },
  });
}

/** Take a claim that was sent back, as a dispatch does. */
export async function takeClaim(request: APIRequestContext, claimId: string) {
  await ok(
    request.post(`/api/claims/${claimId}/take`, {
      headers: AS_AGENT,
      data: { resumes: false },
    }),
  );
}

export async function addStep(
  request: APIRequestContext,
  claimId: string,
  step: { kind: string; name: string; content: string },
) {
  await ok(
    request.post(`/api/claims/${claimId}/steps`, {
      headers: AS_AGENT,
      data: { thread_id: threadOf(claimId), ...step },
    }),
  );
}

export async function failClaim(
  request: APIRequestContext,
  claimId: string,
  reason: string,
) {
  await ok(
    request.post(`/api/claims/${claimId}/failure`, {
      headers: AS_AGENT,
      data: { thread_id: threadOf(claimId), reason },
    }),
  );
}

export async function startDispatch(
  request: APIRequestContext,
  agents: number,
) {
  const started = await request.post("/api/dispatches", {
    headers: AS_AGENT,
    data: { agents },
  });
  return ((await started.json()) as { run_id: number }).run_id;
}

interface EvaluatedClaim {
  claim_id: string;
  handler_decision: string;
  handler_payout: number;
}

/** Start an evaluation of a set's tiny claims, and return it with its copies. */
export async function startEvaluation(
  request: APIRequestContext,
  claimSet: string,
) {
  const started = await request.post("/api/evaluations", {
    headers: AS_AGENT,
    data: { agents: 5, claim_set: claimSet, tiny: true },
  });
  const { run_id } = (await started.json()) as { run_id: number };
  const evaluation = await request.get(`/api/evaluations/${String(run_id)}`, {
    headers: await asDana(request),
  });
  const { claims } = (await evaluation.json()) as { claims: EvaluatedClaim[] };
  return { runId: run_id, claims };
}

export async function finishEvaluation(
  request: APIRequestContext,
  runId: number,
) {
  await ok(
    request.post(`/api/evaluations/${String(runId)}/finish`, {
      headers: AS_AGENT,
    }),
  );
}

export async function finishRun(request: APIRequestContext, runId: number) {
  await ok(
    request.post(`/api/runs/${String(runId)}/finish`, { headers: AS_AGENT }),
  );
}

/** Start a round for Dana, as the agent's service does once she asks for one. */
export async function startRound(request: APIRequestContext) {
  const started = await request.post("/api/rounds", {
    headers: AS_AGENT,
    data: { handler_id: "HND-01" },
  });
  return ((await started.json()) as { round_id: number }).round_id;
}

/** Propose instructions with one line more, as the improver does. */
export async function propose(
  request: APIRequestContext,
  roundId: number,
  line: string,
) {
  const versions = await request.get("/api/versions", {
    headers: await asDana(request),
  });
  const [{ instructions, model, effort }] = (await versions.json()) as [
    { instructions: string; model: string; effort: string },
  ];
  const proposed = await request.post(
    `/api/rounds/${String(roundId)}/proposals`,
    {
      headers: AS_AGENT,
      data: {
        kind: "change",
        instructions: `${instructions}\n${line}`,
        model,
        effort,
        reason: `The agent needs to be told: ${line}`,
      },
    },
  );
  return ((await proposed.json()) as { proposal_id: number }).proposal_id;
}

/** Record Dana's answer to a proposal, as the agent's service does. */
export async function answerProposal(
  request: APIRequestContext,
  roundId: number,
  answer: { proposal_id: number; approved: boolean; reason: string | null },
) {
  await ok(
    request.post(`/api/rounds/${String(roundId)}/decision`, {
      headers: AS_AGENT,
      data: { handler_id: "HND-01", ...answer },
    }),
  );
}
