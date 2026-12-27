"use client";

import { FormEvent, useEffect, useState } from "react";
import { post } from "../lib/post";
import type { ChatDetail } from "../lib/types";

// A half-typed reply is kept per chat, so switching chats and back does not lose it.
const drafts = new Map<string, string>();

export function Actions({ detail, onChange, onTyping }: {
  detail: ChatDetail;
  onChange: () => void;
  onTyping: (typing: boolean) => void;  // for the dots on the test phone
}) {
  const { chat, server_time } = detail;
  const [text, setText] = useState(drafts.get(chat.id) ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const mine = chat.owner === "human";
  const [keyAt, setKeyAt] = useState(0);  // the last key press; 0 if none in the last 3 seconds
  const typing = mine && !!keyAt && !!text.trim();

  useEffect(() => {
    if (!keyAt) return;
    const timer = setTimeout(() => setKeyAt(0), 3000);
    return () => clearTimeout(timer);
  }, [keyAt]);
  // The cleanup also covers switching to another chat, which removes this box.
  useEffect(() => {
    onTyping(typing);
    return () => onTyping(false);
  }, [typing, onTyping]);

  async function act(action: string, body?: unknown) {
    setKeyAt(0);  // sending or returning the chat ends the typing
    setBusy(true);
    setError("");
    const { error } = await post(`chats/${chat.id}/${action}`, body);
    setError(error ?? "");
    setBusy(false);
    onChange();
    return !error;
  }

  function type(value: string) {
    setText(value);
    drafts.set(chat.id, value);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    if (text.trim() && (await act("reply", { text: text.trim() }))) type("");
  }

  if (!chat.can_act) {
    return <p className="actions muted">The demo login can act only on test chats.</p>;
  }
  return (
    <div className="actions">
      <div className="buttons">
        {!chat.opted_out && !mine && (
          <button type="button" className="primary" disabled={busy} onClick={() => act("takeover")}>
            Take over
          </button>
        )}
        {mine && (
          <button type="button" disabled={busy} onClick={() => act("return")}>Return to agent</button>
        )}
        {chat.attention && (
          <button type="button" disabled={busy} onClick={() => act("done", { seen_at: server_time })}>
            Mark as done
          </button>
        )}
      </div>
      {mine && !chat.opted_out && (
        <form className="reply" onSubmit={send}>
          <input value={text} onChange={(e) => type(e.target.value)} maxLength={500}
            onKeyDown={() => setKeyAt(Date.now())}
            aria-label="Reply to the customer" placeholder="Reply to the customer" />
          <button type="submit" className="primary" disabled={busy || !text.trim()}>Send</button>
        </form>
      )}
      {error && <p className="error" role="alert">{error}</p>}
    </div>
  );
}
