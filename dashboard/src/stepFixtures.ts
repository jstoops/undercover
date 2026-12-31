import type { Step } from "./api";

function step(
  step_id: number,
  kind: Step["kind"],
  name: string,
  content: string,
): Step {
  return {
    step_id,
    claim_id: "CLM-1001",
    thread_id: "thread-1",
    kind,
    name,
    content,
    created_at: "2026-11-09T22:36:00+00:00",
  };
}

export const steps: Step[] = [
  step(1, "tool_call", "get_claim", '{"claim_id": "CLM-1001"}'),
  step(2, "tool_result", "get_claim", '{"claim_id":"CLM-1001"}'),
  step(3, "tool_call", "get_policy", '{"policy_id": "POL-2001"}'),
  step(4, "tool_call", "get_claim_history", '{"customer_id": "CUS-3001"}'),
  step(5, "tool_call", "record_decision", '{"decision": "approve"}'),
  step(6, "tool_call", "pay_claim", '{"amount": 1500}'),
  step(
    7,
    "refusal",
    "pay_claim",
    '{"detail":"Claim CLM-1001 is not approved","refused_by":"app"}',
  ),
  step(8, "tool_call", "search_web", "{}"),
  step(9, "tool_result", "search_web", "Not JSON at all"),
  step(10, "reply", "", "Approved $1,500.00; waiting for sign-off."),
];

/** The security check's result, always the first step on a claim. */
export const checkStep = (instructions_found: boolean, reason: string) =>
  step(0, "check", "", JSON.stringify({ reason, instructions_found }));

/** A lookup in the context layer: the call, then what it found and where. */
function lookup(
  step_id: number,
  tool: string,
  asked: object,
  found: object,
  ...files: string[]
): Step[] {
  const sources = files.map((file) => ({
    file,
    system: `The system behind ${file}`,
    owner: "Legal",
    reviewed: "2026-09-01",
  }));
  const content = JSON.stringify({ asked, found: { ...found, sources } });
  return [
    step(step_id, "tool_call", tool, JSON.stringify(asked)),
    step(step_id + 1, "lookup", tool, content),
  ];
}

const seven = { document: "claims_manual", number: 7 };
const interpretation = { ...seven, title: "Interpretation notes" };

/** One of each lookup, on either route: the Gateway puts a target before the name. */
export function lookupSteps(target = ""): Step[] {
  const tool = (name: string) => target + name;
  const WORDING = "policy_wording.md";
  const MANUAL = "claims_manual.md";
  return [
    lookup(
      1,
      tool("lookup_term"),
      { term: "unattended" },
      { definition: "Out of your sight." },
      "glossary.yaml",
    ),
    lookup(
      3,
      tool("lookup_term"),
      { term: "zeppelin" },
      { definition: null },
      "glossary.yaml",
    ),
    lookup(
      5,
      tool("describe_fields"),
      { record: "previous_claim" },
      { fields: [] },
      "data_dictionary.yaml",
    ),
    lookup(
      7,
      tool("get_plan"),
      { plan: "premium" },
      { plans: [] },
      "plans.yaml",
    ),
    lookup(9, tool("get_claim_rules"), {}, { rules: [] }, "claim_rules.yaml"),
    lookup(
      11,
      tool("search_reference_data"),
      { query: "Lisbon strike" },
      { facts: [{}] },
      "reference_data.yaml",
    ),
    lookup(
      13,
      tool("search_reference_data"),
      { query: "monkeys" },
      { facts: [] },
      "reference_data.yaml",
    ),
    lookup(
      15,
      tool("search_documents"),
      { query: "deductible" },
      {
        sections: [
          { number: 1, file: WORDING },
          { number: 10, file: WORDING },
          { number: 6, file: MANUAL },
        ],
      },
      WORDING,
      MANUAL,
    ),
    lookup(
      17,
      tool("search_documents"),
      { query: "zeppelin" },
      { sections: [] },
      WORDING,
      MANUAL,
    ),
    lookup(19, tool("read_section"), seven, interpretation, MANUAL),
    lookup(21, tool("read_section"), seven, interpretation, MANUAL),
  ].flat();
}

/** A search of the customer's memory, what it found and what was saved. */
export function memorySteps(memories: string[]): Step[] {
  const asked = { query: "earlier delays" };
  return [
    step(1, "tool_call", "search_memory", JSON.stringify(asked)),
    step(
      2,
      "memory_search",
      "search_memory",
      JSON.stringify({ asked, found: { memories } }),
    ),
    step(
      3,
      "memory_save",
      "",
      JSON.stringify({ claim: "Claim CLM-1001.", decision: "It was paid." }),
    ),
  ];
}

export function refusalStep(
  name: string,
  refused_by: string,
  detail: string,
): Step {
  return step(1, "refusal", name, JSON.stringify({ detail, refused_by }));
}
