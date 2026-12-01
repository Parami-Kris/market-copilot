import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listKbDocs, type KbDocSummary } from "../api";
import { ArrowRightIcon, BookIcon, SearchIcon } from "../components/Icons";

export default function LearnPage() {
  const [docs, setDocs] = useState<KbDocSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState("");

  useEffect(() => {
    listKbDocs()
      .then(setDocs)
      .catch(() => setError("Couldn't load the guides — is the backend running?"));
  }, []);

  const needle = filter.trim().toLowerCase();
  const shown = (docs ?? []).filter((d) => !needle || d.title.toLowerCase().includes(needle));

  return (
    <div className="learn-page">
      <header className="page-head">
        <span className="page-head__eyebrow">
          <BookIcon size={14} /> Learn
        </span>
        <h1>Investing, explained plainly</h1>
        <p>
          The same guides the assistant answers from: what P/E, beta and volatility mean, how risk tiers are set, how funds are
          taxed. Short, jargon-free, and every term defined.
        </p>
        <label className="search-field">
          <SearchIcon size={16} />
          <input
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder="Search guides"
            aria-label="Search guides"
          />
        </label>
      </header>

      {error && <div className="banner banner--error">{error}</div>}

      <ul className="guide-grid">
        {docs === null && !error
          ? Array.from({ length: 6 }, (_, i) => <li key={i} className="guide-card guide-card--loading" aria-hidden="true" />)
          : shown.map((doc, i) => (
              <li key={doc.slug}>
                <Link to={`/learn/${doc.slug}`} className="guide-card">
                  <span className="guide-card__num">{String(i + 1).padStart(2, "0")}</span>
                  <span className="guide-card__title">{doc.title}</span>
                  <span className="guide-card__go">
                    Read <ArrowRightIcon size={14} />
                  </span>
                </Link>
              </li>
            ))}
      </ul>
      {docs && shown.length === 0 && <p className="muted">No guide matches “{filter}”. Try asking the assistant instead.</p>}
    </div>
  );
}
