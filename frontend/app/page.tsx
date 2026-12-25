"use client";

import { useEffect, useState } from "react";
import { usePoll } from "../lib/usePoll";
import type { ChatDetail, ChatList as List } from "../lib/types";
import { ChatList } from "./ChatList";
import { ChatView } from "./ChatView";

export default function Console() {
  const [selected, setSelected] = useState<string | null>(null);
  const list = usePoll<List>("/api/ops/chats");
  const open = usePoll<ChatDetail>(selected && `/api/ops/chats/${selected}`);

  // The open chat stays in the address bar, so a reload comes back to it.
  useEffect(() => setSelected(new URLSearchParams(window.location.search).get("chat")), []);
  function choose(id: string | null) {
    setSelected(id);
    window.history.replaceState(null, "", id ? `/?chat=${id}` : "/");
  }

  async function logOut() {
    await fetch("/api/logout", { method: "POST" });
    window.location.assign("/login");
  }

  const stale = list.data && (list.error || open.error);

  return (
    <div className={selected ? "app has-chat" : "app"}>
      <header className="top">
        <h1>Dellivery NDR ops</h1>
        {list.data?.role === "demo" && <span className="muted">Demo login: sandbox chats only</span>}
        <button type="button" onClick={logOut}>Log out</button>
      </header>
      {stale && <p className="banner" role="status">Cannot refresh. Showing what was last loaded.</p>}
      <main>
        <nav className="list" aria-label="Chats">
          {list.data
            ? <ChatList chats={list.data.chats} selected={selected} onSelect={choose} />
            : list.error
              ? <p className="empty error">{list.error} Trying again.</p>
              : <p className="empty">Loading chats…</p>}
        </nav>
        <div className="detail">
          {selected && <button type="button" className="back" onClick={() => choose(null)}>← All chats</button>}
          {!selected ? <p className="empty">Choose a chat to read it.</p>
            : open.data ? <ChatView key={open.data.chat.id} detail={open.data} />
              : open.error ? <p className="empty error">{open.error}</p>
                : <p className="empty">Loading the chat…</p>}
        </div>
      </main>
    </div>
  );
}
