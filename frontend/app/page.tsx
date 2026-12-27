"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { usePoll } from "../lib/usePoll";
import type { ChatDetail, ChatList as List } from "../lib/types";
import { ChatList } from "./ChatList";
import { ChatView } from "./ChatView";
import { TestPhone } from "./TestPhone";

export default function Console() {
  const [selected, setSelected] = useState<string | null>(null);
  const [phone, setPhone] = useState(false);
  const [tick, setTick] = useState(0);
  const [teamTyping, setTeamTyping] = useState(false);
  const refresh = () => setTick((n) => n + 1);
  const list = usePoll<List>("/api/ops/chats", tick);
  const open = usePoll<ChatDetail>(selected && `/api/ops/chats/${selected}`, tick);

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
    <div className={["app", selected && "has-chat", phone && "with-phone"].filter(Boolean).join(" ")}>
      <header className="top">
        <h1>Dellivery NDR ops</h1>
        {list.data?.role === "demo" && <span className="muted">Demo login: sandbox chats only</span>}
        <Link href="/numbers" className="nav">Numbers</Link>
        <button type="button" className="toggle" aria-pressed={phone} onClick={() => setPhone(!phone)}>
          {phone ? "Close test chat" : "Test chat"}
        </button>
        <button type="button" onClick={logOut}>Log out</button>
      </header>
      {stale && <p className="banner" role="status">Cannot refresh. Showing what was last loaded.</p>}
      {!!list.data?.contact.orders && (
        <p className="contact">
          <span>
            Contacted within 30 minutes: <strong>{list.data.contact.within_30} of{" "}
            {list.data.contact.daytime}</strong> daytime failures
          </span>
          <span>
            Held overnight: <strong>{list.data.contact.held}</strong>
            {list.data.contact.held_waiting > 0 && ` (${list.data.contact.held_waiting} waiting for 9 AM)`}
          </span>
          {list.data.contact.skipped > 0 && <span>Not messaged: {list.data.contact.skipped}</span>}
        </p>
      )}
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
            : open.data ? <ChatView key={open.data.chat.id} detail={open.data} onChange={refresh}
              onTyping={setTeamTyping} />
              : open.error ? <p className="empty error">{open.error}</p>
                : <p className="empty">Loading the chat…</p>}
        </div>
        {phone && (
          <TestPhone detail={open.data} onSent={refresh} teamTyping={teamTyping}
            onCreated={(id) => { choose(id); refresh(); }} />
        )}
      </main>
    </div>
  );
}
