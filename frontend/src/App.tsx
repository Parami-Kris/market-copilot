import { NavLink, Outlet } from "react-router-dom";

export default function App() {
  return (
    <div className="app-shell">
      <header className="app-header">
        <span className="app-title">Market Copilot</span>
        <nav>
          <NavLink to="/" end>
            Chat
          </NavLink>
          <NavLink to="/learn">Learn</NavLink>
        </nav>
      </header>
      <main className="app-main">
        <Outlet />
      </main>
    </div>
  );
}
