/** Signing in with Supabase Auth: the only module that knows Supabase. */
import { createClient } from "@supabase/supabase-js";

const { auth } = createClient(
  import.meta.env.VITE_SUPABASE_URL,
  import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY,
);

/** Say who is signed in, now and at each change: an email address, or null. */
export function watchSignIn(tell: (email: string | null) => void): () => void {
  const { data } = auth.onAuthStateChange((_, session) => {
    tell(session?.user.email ?? null);
  });
  return () => {
    data.subscription.unsubscribe();
  };
}

/** Sign in, or throw with the reason. */
export async function signIn(email: string, password: string): Promise<void> {
  const { error } = await auth.signInWithPassword({ email, password });
  if (error?.code === "invalid_credentials")
    throw new Error("That email address and password don't match.");
  if (error) throw new Error(`You can't sign in just now: ${error.message}`);
}

/** Sign out in this browser. */
export async function signOut(): Promise<void> {
  await auth.signOut({ scope: "local" });
}

/** The token that shows the backend who is signed in, renewed when it is due. */
export async function accessToken(): Promise<string | undefined> {
  const { data } = await auth.getSession();
  return data.session?.access_token;
}
