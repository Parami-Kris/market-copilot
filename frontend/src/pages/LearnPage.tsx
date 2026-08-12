import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listKbDocs, type KbDocSummary } from "../api";

export default function LearnPage() {
  const [docs, setDocs] = useState<KbDocSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listKbDocs()
      .then(setDocs)
      .catch(() => setError("Couldn't load the docs list — is the backend running?"));
  }, []);

  return (
    <div className="learn-page">
      <h1>Learn</h1>
      <p className="learn-intro">
        Plain-English explanations of the indicators the assistant and risk model use — P/E,
        beta, volatility, correlation, and how they factor into a risk tier.
      </p>
      {error && <p className="chat-error">{error}</p>}
      <ul className="learn-doc-list">
        {docs.map((doc) => (
          <li key={doc.slug}>
            <Link to={`/learn/${doc.slug}`}>{doc.title}</Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
