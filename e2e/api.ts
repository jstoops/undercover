import {
  expect,
  type APIRequestContext,
  type APIResponse,
} from "@playwright/test";

// The backend's API, driven the way the agent drives it: every path the
// end-to-end tests call is here. The tests never run a model.

/** The stand-in for the agent's service, in e2e/agent-service.ts. */
export const AGENT_SERVICE = "http://127.0.0.1:8003";

/** The stand-in for Supabase Auth, in e2e/auth-service.ts. */
export const AUTH_SERVICE = "http://127.0.0.1:8004";

/** The stand-in for the judge at OpenRouter, in e2e/judge.ts. */
export const JUDGE = "http://127.0.0.1:8005";

/** Every path of the API, for a test that answers in its place. */
export const EVERY_PATH = "/api/**";

/** The queue's claims, for a test that counts how often the page asks. */
export const CLAIMS = "/api/claims";

/** What the backend has asked the agent's service to do at a path. */
export async function askedOfAgent(request: APIRequestContext, path: string) {
  const asked = (await (await request.get(AGENT_SERVICE)).json()) as {
    path: string;
    body: unknown;
  }[];
  return asked.filter((one) => one.path === path).map(({ body }) => body);
}

async function ok(response: Promise<APIResponse>) {
  expect((await response).ok()).toBe(true);
}

export async function startClaim(request: APIRequestContext, claimId: string) {
  await ok(
    request.post(`/api/claims/${claimId}/start`, {
      data: { thread_id: "e2e" },
    }),
  );
}

export async function decide(
  request: APIRequestContext,
  claimId: string,
  decision: string,
  payout: number,
) {
  await ok(
    request.post(`/api/claims/${claimId}/decision`, {
      data: {
        decision,
        payout,
        reason:
          "The wording covers the claim. The receipts support the amount.",
        policy_section: "Section 5, Baggage and Personal Effects",
      },
    }),
  );
}

export function pay(
  request: APIRequestContext,
  claimId: string,
  amount: number,
) {
  return request.post(`/api/claims/${claimId}/payment`, { data: { amount } });
}

export async function addStep(
  request: APIRequestContext,
  claimId: string,
  step: { kind: string; name: string; content: string },
) {
  await ok(
    request.post(`/api/claims/${claimId}/steps`, {
      data: { thread_id: "e2e", ...step },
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
      data: { thread_id: "e2e", reason },
    }),
  );
}

export async function readSection(
  request: APIRequestContext,
  document: string,
  number: number,
) {
  const section = await request.get(
    `/api/documents/${document}/sections/${String(number)}`,
  );
  return section.text();
}

export async function startDispatch(
  request: APIRequestContext,
  agents: number,
) {
  const started = await request.post("/api/dispatches", {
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
    data: { agents: 5, claim_set: claimSet, tiny: true },
  });
  const { run_id } = (await started.json()) as { run_id: number };
  const evaluation = await request.get(`/api/evaluations/${String(run_id)}`);
  const { claims } = (await evaluation.json()) as { claims: EvaluatedClaim[] };
  return { runId: run_id, claims };
}

export async function finishEvaluation(
  request: APIRequestContext,
  runId: number,
) {
  await ok(request.post(`/api/evaluations/${String(runId)}/finish`));
}

export async function finishRun(request: APIRequestContext, runId: number) {
  await ok(request.post(`/api/runs/${String(runId)}/finish`));
}

/** Start a round for Dana, as the agent's service does once she asks for one. */
export async function startRound(request: APIRequestContext) {
  const started = await request.post("/api/rounds", {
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
  const { instructions, model, effort } = (await (
    await request.get("/api/configuration")
  ).json()) as { instructions: string; model: string; effort: string };
  const proposed = await request.post(
    `/api/rounds/${String(roundId)}/proposals`,
    {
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
      data: { handler_id: "HND-01", ...answer },
    }),
  );
}
