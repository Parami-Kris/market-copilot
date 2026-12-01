import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import { getKbDoc, type KbDoc } from "../api";
import { ArrowLeftIcon, SparkIcon } from "../components/Icons";

export default function LearnDocPage() {
  const { slug } = useParams<{ slug: string }>();
  const [doc, setDoc] = useState<KbDoc | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!slug) return;
    setDoc(null);
    setError(null);
    getKbDoc(slug).catch(() => setError("Couldn't load that guide.")).then((d) => d && setDoc(d));
  }, [slug]);

  return (
    <div className="learn-doc-page">
      <Link to="/learn" className="back-link">
        <ArrowLeftIcon size={15} /> All guides
      </Link>
      {error && <div className="banner banner--error">{error}</div>}
      {!doc && !error && (
        <div className="doc-skeleton" aria-hidden="true">
          <span />
          <span />
          <span />
          <span />
        </div>
      )}
      {doc && (
        <>
          <article className="markdown-body doc-article">
            <ReactMarkdown>{doc.content}</ReactMarkdown>
          </article>
          <aside className="doc-ask">
            <SparkIcon size={18} />
            <div>
              <strong>Still unclear?</strong>
              <span>Ask about “{doc.title}” and get an answer for your situation, by voice or text.</span>
            </div>
            <Link to={`/ask?ask=${encodeURIComponent(`Explain ${doc.title} simply, with an example`)}`} className="primary-button">
              Ask a question
            </Link>
          </aside>
        </>
      )}
    </div>
  );
}
