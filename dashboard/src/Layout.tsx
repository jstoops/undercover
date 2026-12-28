import { Link, Outlet, useLocation } from "react-router";
import { signOut } from "./auth";
import { useHandler } from "./useHandler";

const SECTIONS = [
  { to: "/", label: "Queue" },
  { to: "/scoreboard", label: "Scoreboard" },
  { to: "/configuration", label: "Configuration" },
  { to: "/improvement", label: "Improvement" },
  { to: "/settings", label: "Settings" },
];

/** An evaluation's copies have six digits, where the queue's claims have four. */
const COPY = /^\/claims\/CLM-\d{6,}$/;

/** The section a page belongs to: a claim's is the queue, or the scoreboard. */
function sectionOf(path: string) {
  if (COPY.test(path)) return "/scoreboard";
  if (path === "/" || path.startsWith("/claims/")) return "/";
  return SECTIONS.slice(1).find(({ to }) => path.startsWith(to))?.to;
}

export function Layout() {
  const current = sectionOf(useLocation().pathname);
  const handler = useHandler();
  return (
    <>
      <header className="top-bar">
        <Link to="/" className="brand">
          UnderCover
        </Link>
        <p className="tagline">Travel insurance claims</p>
        <nav aria-label="Main">
          <ul>
            {SECTIONS.map(({ to, label }) => {
              const here = to === current;
              return (
                <li key={to}>
                  <Link
                    to={to}
                    className={here ? "active" : undefined}
                    aria-current={here ? "page" : undefined}
                  >
                    {label}
                  </Link>
                </li>
              );
            })}
          </ul>
        </nav>
        <div className="signed-in">
          <span>
            <span className="visually-hidden">Signed in as </span>
            {handler.name}
          </span>
          <button type="button" onClick={() => void signOut()}>
            Sign out
          </button>
        </div>
      </header>
      <main className="content">
        <Outlet />
      </main>
    </>
  );
}
