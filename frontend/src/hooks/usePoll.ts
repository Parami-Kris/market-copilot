import { useEffect, useRef, useState } from "react";

export interface Poll<T> {
  data: T | null;
  error: string | null;
  updatedAt: number | null;
}

/**
 * Calls `fetcher` now and every `intervalMs` while the tab is visible (a
 * hidden tab stops polling and refreshes as soon as it's shown again). Keeps
 * the last good data through transient errors. `key` restarts it.
 */
export function usePoll<T>(fetcher: () => Promise<T>, intervalMs: number, key: unknown = null): Poll<T> {
  const [state, setState] = useState<Poll<T>>({ data: null, error: null, updatedAt: null });
  const fetcherRef = useRef(fetcher);
  fetcherRef.current = fetcher;

  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setState({ data: null, error: null, updatedAt: null });

    const tick = async () => {
      clearTimeout(timer);
      if (document.visibilityState === "visible") {
        try {
          const data = await fetcherRef.current();
          if (alive) setState({ data, error: null, updatedAt: Date.now() });
        } catch (err) {
          if (alive) setState((s) => ({ ...s, error: err instanceof Error ? err.message : String(err) }));
        }
      }
      if (alive) timer = setTimeout(tick, intervalMs);
    };
    const onVisible = () => document.visibilityState === "visible" && void tick();

    void tick();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      alive = false;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [intervalMs, key]);

  return state;
}
