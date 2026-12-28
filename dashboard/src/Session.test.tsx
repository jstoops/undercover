import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { paths } from "./api";
import { App } from "./App";
import { signOut } from "./auth";
import { dana } from "./fixtures";
import { stubApi } from "./testing";

const SUPABASE = "https://project.supabase.test/auth/v1";
const TOKEN = `POST ${SUPABASE}/token?grant_type=password`;

const session = {
  access_token: "dana-token",
  refresh_token: "again",
  token_type: "bearer",
  expires_in: 3600,
  user: { id: "1", email: "dana.whitfield@undercover.example" },
};
const dashboard = {
  [TOKEN]: session,
  [`POST ${SUPABASE}/logout?scope=local`]: {},
  "GET /api/me": dana,
  "GET /api/claims": [],
  "GET /api/dispatches/current": null,
};

beforeEach(() => {
  window.history.pushState({}, "", "/");
});

afterEach(async () => {
  cleanup();
  await signOut();
  vi.unstubAllGlobals();
});

async function signIn() {
  const email = await screen.findByLabelText("Email address");
  fireEvent.change(email, { target: { value: session.user.email } });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "a password" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

it("shows no page until a handler signs in, then who it is", async () => {
  const fetched = stubApi(dashboard);
  render(<App />);
  expect(await screen.findByRole("heading", { name: "Sign in" })).toBeDefined();
  expect(screen.queryByRole("navigation")).toBeNull();
  expect(fetched).not.toHaveBeenCalled();
  await signIn();
  expect(await screen.findByText("Dana Whitfield")).toBeDefined();
  expect(
    await screen.findByRole("heading", { name: "Claims queue" }),
  ).toBeDefined();
  const [, asked] = fetched.mock.calls.find(([path]) => path === paths.me) ?? [
    "",
  ];
  expect(new Headers(asked?.headers).get("Authorization")).toBe(
    "Bearer dana-token",
  );
});

it("signs out, back to the form", async () => {
  stubApi(dashboard);
  render(<App />);
  await signIn();
  fireEvent.click(await screen.findByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Password")).toBeDefined();
  expect(screen.queryByText("Dana Whitfield")).toBeNull();
});

it("says when the password is wrong", async () => {
  const fetched = stubApi(dashboard);
  fetched.mockResolvedValueOnce(
    Response.json(
      { error_code: "invalid_credentials", msg: "Invalid login credentials" },
      { status: 400 },
    ),
  );
  render(<App />);
  await signIn();
  expect((await screen.findByRole("alert")).textContent).toBe(
    "That email address and password don't match.",
  );
});

it("tells someone who isn't a handler, and lets them sign out", async () => {
  const detail = "someone@undercover.example isn't one of our claims handlers";
  const answers = stubApi(dashboard);
  const answer = answers.getMockImplementation();
  answers.mockImplementation((path, init) =>
    path === paths.me
      ? Promise.resolve(Response.json({ detail }, { status: 403 }))
      : (answer?.(path, init) ?? Promise.reject(new Error("No answer"))),
  );
  render(<App />);
  await signIn();
  expect((await screen.findByRole("alert")).textContent).toBe(detail);
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  expect(await screen.findByLabelText("Password")).toBeDefined();
});

it("goes back to the form when the sign-in is no longer valid", async () => {
  const answers = stubApi(dashboard);
  const answer = answers.getMockImplementation();
  answers.mockImplementation((path, init) =>
    path === paths.requestDispatch
      ? Promise.resolve(
          Response.json({ detail: "Sign in again" }, { status: 401 }),
        )
      : (answer?.(path, init) ?? Promise.reject(new Error("No answer"))),
  );
  render(<App />);
  await signIn();
  fireEvent.click(
    await screen.findByRole("button", { name: "Start dispatch" }),
  );
  expect(await screen.findByLabelText("Password")).toBeDefined();
});
