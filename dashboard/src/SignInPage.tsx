import { useState } from "react";
import { signIn } from "./auth";

export function SignInPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function submit() {
    setBusy(true);
    setError(undefined);
    try {
      await signIn(email, password);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
      setBusy(false);
    }
  }

  return (
    <main className="sign-in">
      <section className="panel" aria-labelledby="sign-in-heading">
        <p className="sign-in-brand">UnderCover</p>
        <h1 id="sign-in-heading">Sign in</h1>
        <p className="lead">
          The claims dashboard is for UnderCover's claims handlers.
        </p>
        <form
          className="form stacked"
          onSubmit={(event) => {
            event.preventDefault();
            void submit();
          }}
        >
          <label htmlFor="email">Email address</label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
            }}
          />
          <label htmlFor="password">Password</label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(event) => {
              setPassword(event.target.value);
            }}
          />
          <button type="submit" disabled={busy}>
            Sign in
          </button>
          {error && (
            <p role="alert" className="alert">
              {error}
            </p>
          )}
        </form>
      </section>
    </main>
  );
}
