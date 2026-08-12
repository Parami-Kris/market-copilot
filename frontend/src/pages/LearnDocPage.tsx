import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import { getKbDoc, type KbDoc } from "../api";

export default function LearnDocPage() {
  const { slug } = useParams<{ slug: string }>();
  const [doc, setDoc] = useState<KbDoc | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!slug) return;
    setDoc(null);
    setError(null);
    getKbDoc(slug).catch(() => setError("Couldn't load that doc.")).then((d) => d && setDoc(d));
  }, [slug]);

  return (
    <div className="learn-doc-page">
      <Link to="/learn" className="learn-back-link">
        ← back to Learn
      </Link>
      {error && <p className="chat-error">{error}</p>}
      {doc && (
        <article className="markdown-body">
          <ReactMarkdown>{doc.content}</ReactMarkdown>
        </article>
      )}
    </div>
  );
}
