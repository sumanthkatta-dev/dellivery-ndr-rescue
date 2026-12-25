"use client";

import { useState } from "react";
import { LANGUAGES, REASONS, STATES, contacted, when, words } from "../lib/labels";
import type { ChatRow } from "../lib/types";
import { Badge } from "./ui";

type Filters = { state: string; reason: string; language: string; city: string };
const NONE: Filters = { state: "", reason: "", language: "", city: "" };

export function ChatList({ chats, selected, onSelect }: {
  chats: ChatRow[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  // Filters and the search box live here, so a refresh never clears what is being typed.
  const [attentionOnly, setAttentionOnly] = useState(false);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Filters>(NONE);

  const attention = chats.filter((c) => c.attention).length;
  const shown = chats.filter((c) =>
    (!attentionOnly || c.attention)
    && c.awb.toLowerCase().includes(search.trim().toLowerCase())
    && (!filters.state || c.state === filters.state)
    && (!filters.reason || c.reason_code === filters.reason)
    && (!filters.language || (c.language ?? "en") === filters.language)
    && (!filters.city || c.city === filters.city));

  function select(name: keyof Filters, label: string, values: string[], text: (v: string) => string) {
    return (
      <select aria-label={label} value={filters[name]}
        onChange={(e) => setFilters({ ...filters, [name]: e.target.value })}>
        <option value="">{label}: all</option>
        {values.map((v) => <option key={v} value={v}>{text(v)}</option>)}
      </select>
    );
  }
  const present = (pick: (c: ChatRow) => string | null) =>
    [...new Set(chats.map(pick).filter((v): v is string => !!v))].sort();

  return (
    <>
      <div className="tools">
        <div className="tabs">
          <button type="button" aria-pressed={!attentionOnly} onClick={() => setAttentionOnly(false)}>
            All ({chats.length})
          </button>
          <button type="button" aria-pressed={attentionOnly} onClick={() => setAttentionOnly(true)}>
            Needs attention ({attention})
          </button>
        </div>
        <input type="search" placeholder="Search AWB" aria-label="Search AWB"
          value={search} onChange={(e) => setSearch(e.target.value)} />
        <div className="filters">
          {select("state", "State", present((c) => c.state), (v) => STATES[v]?.[0] ?? words(v))}
          {select("reason", "Reason", present((c) => c.reason_code), (v) => REASONS[v] ?? words(v))}
          {select("language", "Language", present((c) => c.language ?? "en"), (v) => LANGUAGES[v] ?? v)}
          {select("city", "City", present((c) => c.city), (v) => v)}
        </div>
      </div>
      <ul className="rows">
        {shown.map((c) => {
          const [state, tone] = STATES[c.state] ?? [words(c.state), "quiet" as const];
          return (
            <li key={c.id}>
              <button type="button" className={c.id === selected ? "row on" : "row"}
                onClick={() => onSelect(c.id)}>
                <span className="line">
                  <strong>{c.awb}</strong>
                  <span className="muted">{when(c.last_message_at)}</span>
                </span>
                <span className="muted">
                  {REASONS[c.reason_code] ?? words(c.reason_code)} · {c.city ?? "City unknown"}
                  {" · "}{LANGUAGES[c.language ?? "en"]}
                </span>
                <span className="badges">
                  <Badge tone={tone}>{state}</Badge>
                  {c.ops_label && <Badge tone="warn">{c.ops_label}</Badge>}
                  {c.attention && c.state !== "needs_ops" && <Badge tone="bad">Needs attention</Badge>}
                  {c.is_test && <Badge tone="quiet">Test</Badge>}
                  {c.is_pilot && <Badge tone="quiet">Pilot</Badge>}
                  {c.contacted_after !== null && (
                    <span className="muted">{contacted(c.contacted_after, c.held_overnight)}</span>
                  )}
                  <span className="muted">
                    {c.owner === "human" ? `With ${c.taken_over_by} · ` : ""}
                    {c.last_sender === "customer" ? "Customer wrote last"
                      : c.last_sender === "human" ? "A person wrote last"
                        : c.last_sender ? "Agent wrote last" : "No messages"}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {!shown.length && (
        <p className="empty">
          {chats.length ? "No chats match these filters." : "No chats yet. They appear here as soon as one starts."}
        </p>
      )}
    </>
  );
}
