import {
  cleanup,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Step } from "./api";
import {
  customer,
  heldClaim,
  marcus,
  paidClaim,
  policy,
  sentBackClaim,
} from "./fixtures";
import { renderAt, stubApi } from "./testing";

// What a handler does with a payout that waits for sign-off.

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const records = {
  "GET /api/policies/POL-2001": policy,
  "GET /api/customers/CUS-3001": customer,
};

function region(name: string) {
  return within(screen.getByRole("region", { name }));
}

it("lets a handler sign off a held payment, which pays it", async () => {
  const routes: Record<string, unknown> = {
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
    "POST /api/claims/CLM-1003/sign-off": paidClaim,
  };
  const fetchMock = stubApi(routes, (key) => {
    if (key === "POST /api/claims/CLM-1003/sign-off")
      routes["GET /api/claims/CLM-1003"] = paidClaim;
  });
  renderAt("/claims/CLM-1003");
  expect(
    await screen.findByText(/The payment is held until a handler signs it off/),
  ).toBeDefined();
  const button = screen.getByRole("button", { name: "Sign off and pay" });
  expect(screen.getByText(/^You answer as Dana Whitfield\./)).toBeDefined();
  fireEvent.click(button);
  expect(await screen.findByText(/Signed off by Dana Whitfield/)).toBeDefined();
  expect(
    region("The agent's decision").getByText(/^Paid/).textContent,
  ).toContain("$1,500.00");
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  expect(post?.[1]?.body).toBe("{}");
});

it("tells a handler who can't sign off a held payment why", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
  });
  renderAt("/claims/CLM-1003", marcus);
  expect(await screen.findByText(/You can't sign it off/)).toBeDefined();
  expect(screen.queryByRole("button", { name: "Sign off and pay" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
});

it("lets a handler send a held payment back with a note", async () => {
  const routes: Record<string, unknown> = {
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
    "POST /api/claims/CLM-1003/send-back": sentBackClaim,
  };
  const fetchMock = stubApi(routes, (key) => {
    if (key === "POST /api/claims/CLM-1003/send-back")
      routes["GET /api/claims/CLM-1003"] = sentBackClaim;
  });
  const posted = () =>
    fetchMock.mock.calls.filter(([, init]) => init?.method === "POST");
  renderAt("/claims/CLM-1003");
  const button = await screen.findByRole("button", { name: "Send back" });
  const note = screen.getByLabelText<HTMLTextAreaElement>(
    /What to look at again/,
  );
  expect(note.maxLength).toBe(1000);
  fireEvent.change(note, { target: { value: "   " } });
  fireEvent.click(button);
  expect(screen.getByRole("alert").textContent).toBe(
    "Say what the agent should look at again first.",
  );
  expect(posted()).toEqual([]);
  fireEvent.change(note, {
    target: { value: " Look at the deductible again. " },
  });
  expect(screen.queryByRole("alert")).toBeNull();
  fireEvent.click(button);
  expect(
    await screen.findByText(/waiting for the next dispatch/),
  ).toBeDefined();
  expect(screen.getByText("Sent back")).toBeDefined();
  expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
  expect(posted().map(([, init]) => init?.body)).toEqual([
    JSON.stringify({ note: "Look at the deductible again." }),
  ]);
});

it("says when a send back is refused", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
  });
  renderAt("/claims/CLM-1003");
  const button = await screen.findByRole("button", { name: "Send back" });
  fireEvent.change(screen.getByLabelText(/What to look at again/), {
    target: { value: "Again, please." },
  });
  fireEvent.click(button);
  expect((await screen.findByRole("alert")).textContent).toBe(
    "No route for POST /api/claims/CLM-1003/send-back",
  );
});

it("says when the agent is looking at a claim again", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": { ...sentBackClaim, status: "in_progress" },
    "GET /api/claims/CLM-1003/steps": [],
  });
  renderAt("/claims/CLM-1003");
  expect(
    await screen.findByText("The agent is looking at this claim again."),
  ).toBeDefined();
});

it("shows each decision sent back beside the current one, newest first", async () => {
  const [first] = sentBackClaim.sent_back;
  const second = {
    ...first,
    payout: 1400,
    note: "Nearly.",
    sent_back_at: "2026-11-09T23:30:00+00:00",
  };
  const note: Step = {
    step_id: 1,
    claim_id: "CLM-1003",
    thread_id: "thread-1",
    kind: "sent_back",
    name: "Dana Whitfield",
    content: first.note,
    created_at: first.sent_back_at,
  };
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": { ...paidClaim, sent_back: [first, second] },
    "GET /api/claims/CLM-1003/steps": [note],
  });
  renderAt("/claims/CLM-1003");
  await screen.findByRole("region", { name: "The agent's decision" });
  expect(region("The agent's decision").getByText(/^Paid/)).toBeDefined();
  const headings = screen
    .getAllByRole("heading", { level: 3, name: /sent back/ })
    .map(({ textContent }) => textContent);
  expect(headings).toEqual(["Decision 2, sent back", "Decision 1, sent back"]);
  const earliest = region("Decision 1, sent back");
  expect(earliest.getByText(first.note)).toBeDefined();
  expect(earliest.getByText(/Dana Whitfield's note/)).toBeDefined();
  expect(
    earliest.getByText("$1,500.00", { selector: ".payout-large" }),
  ).toBeDefined();
  expect(region("Decision 2, sent back").getByText("Nearly.")).toBeDefined();
  const [step] = within(
    screen.getByRole("list", { name: "Steps" }),
  ).getAllByRole("listitem");
  expect(step.textContent).toContain(
    "Dana Whitfield sent the decision backLook at the deductible again.",
  );
});

it("says when a sign-off is refused", async () => {
  stubApi({
    ...records,
    "GET /api/claims/CLM-1003": heldClaim,
    "GET /api/claims/CLM-1003/steps": [],
  });
  renderAt("/claims/CLM-1003");
  fireEvent.click(
    await screen.findByRole("button", { name: "Sign off and pay" }),
  );
  await waitFor(() => {
    expect(screen.getByRole("alert").textContent).toBe(
      "No route for POST /api/claims/CLM-1003/sign-off",
    );
  });
});
