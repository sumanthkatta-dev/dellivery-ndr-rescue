"use client";

import { FormEvent, useEffect, useRef, useState } from "react";
import { LANGUAGES, REASONS } from "../lib/labels";
import { post } from "../lib/post";
import type { ChatDetail } from "../lib/types";

const CITIES = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad", "Pune", "Jaipur"];

/** The customer's side of a test chat: only what a customer would see. */
export function TestPhone({ detail, onCreated, onSent }: {
  detail: ChatDetail | null;
  onCreated: (id: string) => void;
  onSent: () => void;
}) {
  const test = detail?.chat.can_type ? detail : null;
  const [form, setForm] = useState({ reason: "FUTURE_DELIVERY_REQUESTED", language: "en", city: "Mumbai" });
  const [starting, setStarting] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState("");
  const [error, setError] = useState("");
  const [askNew, setAskNew] = useState(false);
  const request = useRef("");  // one id per new chat, so a double click makes one order
  const screen = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);

  useEffect(() => {
    if (atBottom.current && screen.current) screen.current.scrollTop = screen.current.scrollHeight;
  }, [test?.messages.length, sending]);

  async function start(event: FormEvent) {
    event.preventDefault();
    setStarting(true);
    setError("");
    request.current ||= crypto.randomUUID();
    const { error, data } = await post("test-chats", { ...form, request_id: request.current });
    setStarting(false);
    if (error) return setError(error);
    request.current = "";
    setAskNew(false);
    onCreated(data.id);
  }

  async function send(event: FormEvent) {
    event.preventDefault();
    const said = text.trim();
    if (!said || !test || sending) return;
    setSending(said);
    setError("");
    atBottom.current = true;
    const { error } = await post(`chats/${test.chat.id}/customer`, { text: said });
    setSending("");
    if (error) setError(error);
    else setText("");
    onSent();
  }

  function choose(name: keyof typeof form, label: string, values: [string, string][]) {
    return (
      <label>
        {label}
        <select value={form[name]} onChange={(e) => {
          request.current = "";
          setForm({ ...form, [name]: e.target.value });
        }}>
          {values.map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select>
      </label>
    );
  }

  return (
    <aside className="phone" aria-label="Test chat: the customer's phone">
      <div className="handset">
        <header>
          <strong>Customer&apos;s phone</strong>
          {test && !askNew && <button type="button" onClick={() => setAskNew(true)}>New chat</button>}
        </header>
        {!test || askNew ? (
          <form className="new-test" onSubmit={start}>
            <p>Start a test order and play the customer. Watch the ops view beside it.</p>
            {choose("reason", "Why the delivery failed", Object.entries(REASONS))}
            {choose("language", "Customer's language", Object.entries(LANGUAGES))}
            {choose("city", "City", CITIES.map((c) => [c, c]))}
            <button type="submit" className="primary" disabled={starting}>
              {starting ? "Starting…" : "Start test chat"}
            </button>
            {test && <button type="button" onClick={() => setAskNew(false)}>Cancel</button>}
          </form>
        ) : (
          <>
            <div className="screen" ref={screen} onScroll={(e) => {
              const el = e.currentTarget;
              atBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 40;
            }}>
              {test.messages.map((m) => (
                <p key={m.id} className={m.sender === "customer" ? "sms out" : "sms in"}>{m.text}</p>
              ))}
              {sending && !test.messages.some((m) => m.sender === "customer" && m.text === sending)
                && <p className="sms out pending">{sending}</p>}
            </div>
            <form className="reply" onSubmit={send}>
              <input value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
                aria-label="Message as the customer" placeholder="Type as the customer" />
              <button type="submit" className="primary" disabled={!text.trim() || !!sending}>Send</button>
            </form>
          </>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <p className="muted note">
          Do not type real personal details. Anyone with the demo login can read this chat.
        </p>
      </div>
    </aside>
  );
}
