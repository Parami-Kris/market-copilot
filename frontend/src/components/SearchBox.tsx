import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getUniverse, type UniverseItem } from "../api";
import { instrumentPath } from "../format";
import { SearchIcon } from "./Icons";

const MAX_RESULTS = 8;

function score(item: UniverseItem, needle: string): number {
  const name = item.name.toLowerCase();
  const ticker = item.ticker.toLowerCase().replace("^", "");
  if (ticker === needle) return 0;
  if (ticker.startsWith(needle)) return 1;
  if (name.startsWith(needle)) return 2;
  if (name.split(/\s+/).some((w) => w.startsWith(needle))) return 3;
  if (name.includes(needle) || ticker.includes(needle)) return 4;
  return -1;
}

export default function SearchBox() {
  const [items, setItems] = useState<UniverseItem[]>([]);
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    getUniverse()
      .then(setItems)
      .catch(() => setItems([]));
  }, []);

  // Ctrl/Cmd+K focuses search from anywhere.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        input.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const results = useMemo(() => {
    const needle = text.trim().toLowerCase();
    if (!needle) return items.filter((i) => i.kind === "index").concat(items.filter((i) => i.kind === "stock").slice(0, 4));
    return items
      .map((item) => ({ item, s: score(item, needle) }))
      .filter((r) => r.s >= 0)
      .sort((a, b) => a.s - b.s)
      .slice(0, MAX_RESULTS)
      .map((r) => r.item);
  }, [items, text]);

  function go(item: UniverseItem | undefined) {
    if (!item) return;
    navigate(instrumentPath(item.symbol));
    setText("");
    setOpen(false);
    input.current?.blur();
  }

  return (
    <div className="search" onBlur={(e) => !e.currentTarget.contains(e.relatedTarget as Node) && setOpen(false)}>
      <SearchIcon size={16} />
      <input
        ref={input}
        type="search"
        value={text}
        placeholder="Search stocks & indices"
        aria-label="Search stocks and indices"
        role="combobox"
        aria-expanded={open}
        aria-controls="search-results"
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(a + 1, results.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === "Enter") {
            go(results[active]);
          } else if (e.key === "Escape") {
            setOpen(false);
            input.current?.blur();
          }
        }}
      />
      <kbd className="search__kbd">Ctrl K</kbd>
      {open && results.length > 0 && (
        <ul className="search__results" id="search-results" role="listbox">
          {results.map((item, i) => (
            <li key={item.symbol} role="option" aria-selected={i === active}>
              <button
                type="button"
                className={i === active ? "is-active" : ""}
                onMouseEnter={() => setActive(i)}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => go(item)}
              >
                <span className={`search__badge search__badge--${item.kind}`}>{item.kind === "index" ? "IDX" : "NSE"}</span>
                <span className="search__name">{item.name}</span>
                <span className="search__ticker">{item.ticker.replace("^", "")}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
