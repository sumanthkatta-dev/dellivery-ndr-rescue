"use client";

import { useEffect, useRef } from "react";
import { ACTIONS, COMPLAINTS, LANGUAGES, REASONS, STATES, WRITES, contacted, day, when, words } from "../lib/labels";
import type { ChatDetail, Understood } from "../lib/types";
import { Actions } from "./Actions";
import { Badge } from "./ui";

function Reading({ fields, by }: { fields: Understood | null; by: string | null }) {
  if (!by || !fields) return <p className="reading muted">Reading not recorded</p>;
  if (by.startsWith("Not read")) return <p className="reading muted">{by}</p>;
  const items: [string, string][] = [];
  if (fields.complaint) {
    items.push(["Complaint", fields.complaint.map((kind) => COMPLAINTS[kind] ?? words(kind)).join(", ")]);
  }
  if (fields.day) items.push(["Day", day(fields.day)]);
  if (fields.slot) items.push(["Slot", fields.slot]);
  if (fields.refused_days) items.push(["Refused days", fields.refused_days.map(day).join(", ")]);
  if (fields.refused_slots) items.push(["Refused slots", fields.refused_slots.join(", ")]);
  if (fields.request) items.push(["Request", ACTIONS[fields.request] ?? words(fields.request)]);
  if (fields.asked) items.push(["Asked about", fields.asked.map(words).join(", ")]);
  if (fields.answer) items.push(["Answer", fields.answer === "yes" ? "Yes" : "No"]);
  if (fields.noticed) items.push(["Noticed", fields.noticed.join(", ")]);
  return (
    <div className="reading">
      {items.length
        ? items.map(([name, value]) => <span key={name}><em>{name}</em> {value}</span>)
        : <span>Nothing to act on</span>}
      <span className="by">Read by {by}</span>
    </div>
  );
}

export function ChatView({ detail, onChange, onTyping }: {
  detail: ChatDetail;
  onChange: () => void;
  onTyping: (typing: boolean) => void;
}) {
  const { chat, messages, events, writes, ai_calls } = detail;
  // At wide widths the message pane scrolls; on narrow screens the whole chat body does. So we
  // watch a marker after the last message instead of either one's scroll position.
  const body = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const atBottom = useRef(true);
  const [state, tone] = STATES[chat.state] ?? [words(chat.state), "quiet" as const];

  // Follow new messages only if the reader was already at the bottom.
  useEffect(() => {
    if (atBottom.current) end.current?.scrollIntoView({ block: "end" });
  }, [messages.length]);

  const cost = ai_calls.reduce((sum, call) => sum + call.cost_usd, 0);

  return (
    <div className="chat">
      <header className="chat-head">
        <h2>{chat.awb}</h2>
        <span className="badges">
          <Badge tone={tone}>{state}</Badge>
          {chat.ops_label && <Badge tone="warn">{chat.ops_label}</Badge>}
          {chat.is_test && <Badge tone="quiet">Test chat</Badge>}
          {chat.is_pilot && <Badge tone="quiet">Pilot</Badge>}
          {(chat.owner === "human" || chat.state !== "opted_out") && (
            <Badge tone={chat.owner === "human" ? "warn" : "quiet"}>
              {chat.owner === "human" ? `With ${chat.taken_over_by}` : "With the agent"}
            </Badge>
          )}
        </span>
        <p className="muted">
          {REASONS[chat.reason_code] ?? words(chat.reason_code)} · {chat.city ?? "City unknown"} ·{" "}
          {LANGUAGES[chat.language ?? "en"]}
          {chat.phone_last2 && ` · Phone ••••••••${chat.phone_last2}`}
        </p>
        {chat.contacted_after !== null && (
          <p className="muted">{contacted(chat.contacted_after, chat.held_overnight)}</p>
        )}
        {chat.dispute && <p className="muted">Customer disputes: {words(chat.dispute)}</p>}
        <p className="outcome">{chat.outcome}</p>
        {chat.why && <p className="why"><strong>Needs attention.</strong> {chat.why}</p>}
      </header>

      <div className="chat-body" ref={body}
        onScrollCapture={() => {
          atBottom.current = end.current!.getBoundingClientRect().top
            <= body.current!.getBoundingClientRect().bottom + 40;
        }}>
        <div className="messages">
          {!messages.length && <p className="empty">No messages yet.</p>}
          {messages.map((m) => (
            <div key={m.id} className={`message ${m.sender}`}>
              <span className="who muted">
                {m.sender === "agent" ? "Agent" : m.sender === "human" ? m.author : "Customer"}
                {" · "}{when(m.created_at)}
              </span>
              <p className="bubble" lang={m.sender === "agent" ? chat.language ?? "en" : undefined}>
                {m.text}
              </p>
              {m.english && <p className="english">In English: {m.english}</p>}
              {m.sender === "customer" && <Reading fields={m.understood} by={m.read_by} />}
            </div>
          ))}
          <div ref={end} />
        </div>

        <aside className="side">
          <section>
            <h3>TMS writes</h3>
            {!writes.length && <p className="muted">Nothing has been written to the TMS.</p>}
            {writes.map((w) => {
              const [label, writeTone] = WRITES[w.status] ?? [words(w.status), "quiet" as const];
              return (
                <div key={w.id} className="item">
                  <strong>{ACTIONS[w.action] ?? words(w.action)}</strong>
                  <Badge tone={writeTone}>{label}</Badge>
                  <span className="muted">
                    {["date", "slot", "line1", "landmark", "city", "pincode", "reason"]
                      .filter((key) => w.payload[key]).map((key) =>
                        key === "date" ? day(w.payload[key]) : w.payload[key]).join(", ")}
                  </span>
                  <span className="muted">
                    {when(w.created_at)} · {w.tries} {w.tries === 1 ? "try" : "tries"}
                  </span>
                </div>
              );
            })}
          </section>
          <section>
            <h3>Timeline</h3>
            {!events.length && <p className="muted">No events yet.</p>}
            {events.map((e) => (
              <div key={e.id} className="item">
                <span>{words(e.event)}{e.detail && `: ${words(e.detail)}`}</span>
                <span className="muted">{when(e.created_at)}</span>
              </div>
            ))}
          </section>
          <section>
            <h3>AI use</h3>
            {!ai_calls.length && <p className="muted">Gemini was not used.</p>}
            {ai_calls.length > 0 && (
              <p>{ai_calls.length} {ai_calls.length === 1 ? "call" : "calls"}, ${cost.toFixed(5)}</p>
            )}
            {ai_calls.map((c) => (
              <div key={c.id} className="item">
                <span>{c.model} · {words(c.result)}</span>
                <span className="muted">
                  {c.input_tokens} in, {c.output_tokens} out · {c.ms} ms
                </span>
              </div>
            ))}
          </section>
        </aside>
      </div>
      <Actions detail={detail} onChange={onChange} onTyping={onTyping} />
    </div>
  );
}
