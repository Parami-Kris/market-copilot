import { NavLink, Outlet, useLocation } from "react-router-dom";
import { BookIcon, ChartIcon, SparkIcon } from "./components/Icons";
import Logo from "./components/Logo";
import { MarketStatus } from "./components/Market";
import SearchBox from "./components/SearchBox";
import TickerTape from "./components/TickerTape";

export default function App() {
  // Markets home already shows the four indices as big cards.
  const onHome = useLocation().pathname === "/";
  return (
    <div className="app-shell">
      <header className="app-header">
        <div className="app-header__row">
          <NavLink to="/" className="brand" end>
            <Logo />
            <span className="brand__name">
              Market <span>Copilot</span>
            </span>
          </NavLink>
          <SearchBox />
          <nav className="app-nav" aria-label="Main">
            <NavLink to="/" end>
              <ChartIcon size={16} /> Markets
            </NavLink>
            <NavLink to="/ask">
              <SparkIcon size={16} /> Ask
            </NavLink>
            <NavLink to="/learn">
              <BookIcon size={16} /> Learn
            </NavLink>
          </nav>
          <span className="app-header__status">
            <MarketStatus />
          </span>
        </div>
        {!onHome && <TickerTape />}
      </header>
      <main className="app-main">
        <Outlet />
      </main>
      <footer className="app-footer">
        <span className="app-footer__name">
          <Logo size={18} /> Market Copilot – AI Investing Research &amp; Risk Co-pilot
        </span>
        <span>
          Educational information, not investment advice · Market data from Yahoo Finance, about a minute behind NSE
        </span>
      </footer>
    </div>
  );
}
