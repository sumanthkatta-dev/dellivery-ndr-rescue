"use client";

import { FormEvent, Fragment, useEffect, useRef, useState } from "react";
import { LANGUAGES, REASONS } from "../lib/labels";
import { post } from "../lib/post";
import type { ChatDetail } from "../lib/types";

const CITIES = ["Mumbai", "Delhi", "Bengaluru", "Chennai", "Hyderabad", "Pune", "Jaipur"];
const FROM = { agent: "Automated assistant", human: "Support team" };

/** A message on its way. after: the newest message id when it was sent. posted: the chat as it
 *  was on screen when the server answered, so the next read of it can be told apart. */
type Sent = { chat: string; text: string; after: number; posted: ChatDetail | null | false };

/** The customer's side of a test chat: only what a customer would see. */
export function TestPhone({ detail, teamTyping, onCreated, onSent }: {
  detail: ChatDetail | null;
  teamTyping: boolean;  // someone is typing in the ops reply box of this chat
  onCreated: (id: string) => void;
  onSent: () => void;
}) {
  const test = detail?.chat.can_type ? detail : null;
  const [form, setForm] = useState({ reason: "FUTURE_DELIVERY_REQUESTED", language: "en", city: "Mumbai" });
  const [starting, setStarting] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState("");
  const [sent, setSent] = useState<Sent | null>(null);
  const shown = useRef(detail);  // the newest detail, for use after an await
  shown.current = detail;
  const [error, setError] = useState("");
  const [askNew, setAskNew] = useState(false);
  const request = useRef("");  // one id per new chat, so a double click makes one order
  const screen = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);

  // The server answers before the page has read the reply, so what is on screen follows the
  // chat's messages, not the request.
  const mine = sent && test && sent.chat === test.chat.id ? sent : null;
  const newer = mine ? test!.messages.filter((m) => m.id > mine.after) : [];
  const readSince = !!mine && mine.posted !== false && detail !== mine.posted;
  const pending = mine && !readSince && !newer.some((m) => m.sender === "customer")
    ? mine.text : "";
  const typing = !!mine && !readSince && !newer.some((m) => m.sender !== "customer")
    && test!.chat.owner !== "human" && test!.chat.state !== "needs_ops"
    && test!.chat.state !== "opted_out" && !test!.chat.opted_out;
  // Only with a person's chat, so it can never show beside the agent's dots.
  const team = teamTyping && test?.chat.owner === "human"
    && test.chat.state !== "opted_out" && !test.chat.opted_out;

  useEffect(() => {
    if (atBottom.current && screen.current) screen.current.scrollTop = screen.current.scrollHeight;
  }, [test?.messages.length, pending, typing, team]);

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
    const id = test.chat.id;
    setSent({ chat: id, text: said, after: test.messages.at(-1)?.id ?? 0, posted: false });
    const { error } = await post(`chats/${id}/customer`, { text: said });
    setSending("");
    if (error) {
      setSent(null);
      setError(error);
    } else {
      setSent((old) => old && { ...old, posted: shown.current });
      setText("");
    }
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
              {test.messages.map((m, i) => (
                <Fragment key={m.id}>
                  {m.sender !== "customer" && m.sender !== test.messages[i - 1]?.sender
                    && <p className="sms-from">{FROM[m.sender]}</p>}
                  <p className={m.sender === "customer" ? "sms out" : "sms in"}>{m.text}</p>
                </Fragment>
              ))}
              {pending && <p className="sms out pending">{pending}</p>}
              {team && test.messages.at(-1)?.sender !== "human"
                && <p className="sms-from">{FROM.human}</p>}
              {(typing || team) && <p className="sms in typing" aria-hidden="true"><i /><i /><i /></p>}
            </div>
            {/* Always here: a status that appears with its text already in it may not be read. */}
            <span className="sr-only" role="status">
              {typing ? "Assistant is typing" : team ? "Support team is typing" : ""}
            </span>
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
