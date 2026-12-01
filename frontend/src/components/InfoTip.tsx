import { useEffect, useId, useRef, useState } from "react";
import { GLOSSARY, type GlossaryId } from "./glossary";
import { InfoIcon } from "./Icons";

interface InfoTipProps {
  id: GlossaryId;
  onAsk?: (question: string) => void;
}

export default function InfoTip({ id, onAsk }: InfoTipProps) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  const popId = useId();
  const entry = GLOSSARY[id];

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  return (
    <span className="infotip" ref={ref}>
      <button
        type="button"
        className="infotip__trigger"
        aria-label={`What is ${entry.term}?`}
        aria-expanded={open}
        aria-controls={popId}
        onClick={() => setOpen((o) => !o)}
      >
        <InfoIcon size={13} />
      </button>
      {open && (
        <span className="infotip__pop" id={popId} role="tooltip">
          <strong>{entry.term}</strong>
          <span>{entry.text}</span>
          {onAsk && (
            <button
              type="button"
              className="infotip__ask"
              onClick={() => {
                setOpen(false);
                onAsk(`Explain ${entry.term} simply, with an example.`);
              }}
            >
              Ask for a simple explanation →
            </button>
          )}
        </span>
      )}
    </span>
  );
}
