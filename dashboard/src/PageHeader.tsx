import type { ReactNode } from "react";
import { Link } from "react-router";

interface Props {
  title: ReactNode;
  /** One line that says what the page is for. */
  purpose?: ReactNode;
  /** The page above this one, for a page about one thing in a list. */
  back?: { to: string; label: string };
  /** What stands beside the title, such as a status. */
  children?: ReactNode;
}

/** The top of every page: where you are, and what the page is for. */
export function PageHeader({
  title,
  purpose,
  back,
  children,
}: Readonly<Props>) {
  return (
    <header className="page-header">
      {back && (
        <Link to={back.to} className="back">
          {back.label}
        </Link>
      )}
      <div className="page-title">
        <h1>{title}</h1>
        {children}
      </div>
      {purpose && <p className="lead">{purpose}</p>}
    </header>
  );
}
