import type { ReactNode } from "react";

interface Props {
  /** What the page shows, as a sentence starts, such as "The queue". */
  what: string;
  error: string | undefined;
  /** Whether there is something to show already. */
  loaded: boolean;
  /** Try again, for a page that doesn't refresh by itself. */
  onRetry?: () => void;
}

/** Why a page has nothing to show yet: it is loading, or it couldn't load. */
export function PageState({ what, error, loaded, onRetry }: Readonly<Props>) {
  if (loaded) return null;
  if (!error)
    return (
      <div className="panel page-state" aria-busy="true">
        <p>Loading…</p>
      </div>
    );
  return (
    <div className="panel page-state">
      <p role="alert" className="alert">
        {what} could not be loaded: {error}
      </p>
      {onRetry ? (
        <button type="button" className="button" onClick={onRetry}>
          Try again
        </button>
      ) : (
        <p>
          The page keeps trying every two seconds. If this doesn't clear, check
          that the backend is running.
        </p>
      )}
    </div>
  );
}

/** What a list says when there is nothing in it, and what to do about it. */
export function Empty({
  title,
  children,
}: Readonly<{ title: string; children: ReactNode }>) {
  return (
    <div className="panel page-state">
      <h2>{title}</h2>
      <p>{children}</p>
    </div>
  );
}
