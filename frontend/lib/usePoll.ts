"use client";

import { useEffect, useState } from "react";

type Poll<T> = { data: T | null; error: string; loading: boolean };

/**
 * Reads url every 3 seconds. The next read starts only after the last one ends, nothing is read
 * while the tab is hidden, and a failed read keeps the old data on screen.
 */
export function usePoll<T>(url: string | null, tick = 0): Poll<T> {
  const [state, setState] = useState<Poll<T> & { url: string | null }>(
    { url, data: null, error: "", loading: true });

  useEffect(() => {
    if (!url) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const abort = new AbortController();

    async function read() {
      if (!document.hidden) {
        try {
          const reply = await fetch(url!, { cache: "no-store", signal: abort.signal });
          if (reply.status === 401) return window.location.assign("/login");
          if (!reply.ok) {
            throw new Error(reply.status === 404 ? "This chat was not found." : "Server error.");
          }
          const data = (await reply.json()) as T;
          if (!stopped) setState({ url, data, error: "", loading: false });
        } catch (problem) {
          if (stopped) return;
          const error = problem instanceof Error && problem.message.endsWith(".")
            ? problem.message : "Cannot reach the server.";
          setState((old) => ({ url, data: old.url === url ? old.data : null, error, loading: false }));
        }
      }
      if (!stopped) timer = setTimeout(read, 3000);
    }

    read();
    return () => {
      stopped = true;
      abort.abort();
      clearTimeout(timer);
    };
  }, [url, tick]); // a new tick reads at once, keeping what is on screen

  // Just after the url changes, the data held is for the old one: do not show it.
  return state.url === url ? state : { data: null, error: "", loading: true };
}
