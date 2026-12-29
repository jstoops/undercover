import { useState } from "react";
import { sendJson, type ApiPath } from "./api";

interface Submission<T> {
  busy: boolean;
  error: string | undefined;
  answer: T | undefined;
  submit: (body: unknown) => Promise<void>;
}

/** Send a form to the API, keeping its answer, or why it was refused. */
export function useSubmit<T>(
  path: ApiPath<T>,
  onDone: () => void,
  method: "POST" | "PUT" = "POST",
): Submission<T> {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const [answer, setAnswer] = useState<T>();

  async function submit(body: unknown) {
    setBusy(true);
    setError(undefined);
    setAnswer(undefined);
    try {
      setAnswer(await sendJson(method, path, body));
      onDone();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      setBusy(false);
    }
  }

  return { busy, error, answer, submit };
}
