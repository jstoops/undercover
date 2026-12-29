import { useEffect, useState, type ReactNode } from "react";
import { paths } from "./api";
import { signOut, watchSignIn } from "./auth";
import { SignInPage } from "./SignInPage";
import { useApi } from "./useApi";
import { HandlerContext } from "./useHandler";

/** Shows the dashboard to a signed-in handler, and the sign-in form to others. */
export function Session({ children }: Readonly<{ children: ReactNode }>) {
  const [email, setEmail] = useState<string | null>();
  useEffect(() => watchSignIn(setEmail), []);
  if (email === undefined) return null;
  if (email === null) return <SignInPage />;
  return <SignedIn key={email}>{children}</SignedIn>;
}

function SignedIn({ children }: Readonly<{ children: ReactNode }>) {
  const { data: handler, error } = useApi(paths.me, false);
  if (handler)
    return <HandlerContext value={handler}>{children}</HandlerContext>;
  if (!error) return null;
  return (
    <main className="sign-in">
      <section className="panel" aria-labelledby="refused-heading">
        <h1 id="refused-heading">You can't use the dashboard yet</h1>
        <p role="alert" className="alert">
          {error}
        </p>
        <button type="button" className="button" onClick={() => void signOut()}>
          Sign out
        </button>
      </section>
    </main>
  );
}
