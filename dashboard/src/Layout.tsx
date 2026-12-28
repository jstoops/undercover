import { NavLink, Outlet } from "react-router";
import { signOut } from "./auth";
import { useHandler } from "./useHandler";

export function Layout() {
  const handler = useHandler();
  return (
    <>
      <header className="top-bar">
        <NavLink to="/" className="brand">
          UnderCover
        </NavLink>
        <p className="tagline">Travel insurance claims</p>
        <nav aria-label="Main">
          <ul>
            <li>
              <NavLink to="/" end>
                Queue
              </NavLink>
            </li>
            <li>
              <NavLink to="/scoreboard">Scoreboard</NavLink>
            </li>
            <li>
              <NavLink to="/configuration">Configuration</NavLink>
            </li>
            <li>
              <NavLink to="/improvement">Improvement</NavLink>
            </li>
            <li>
              <NavLink to="/settings">Settings</NavLink>
            </li>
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
