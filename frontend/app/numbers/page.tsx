"use client";

import Link from "next/link";
import { useState } from "react";
import type { Numbers } from "../../lib/types";
import { REASONS, words } from "../../lib/labels";
import { usePoll } from "../../lib/usePoll";

// Below this many, a percentage or a median says more about luck than about the agent.
const ENOUGH = 5;
const TARGET = 10; // rupees of AI cost per rescue

export default function NumbersPage() {
  // Until the box is touched, the server decides: test chats in for the demo login only.
  const [tests, setTests] = useState<boolean | null>(null);
  const { data, error } = usePoll<Numbers>(
    tests === null ? "/api/ops/numbers" : `/api/ops/numbers?tests=${tests}`);

  return (
    <>
      <header className="top">
        <h1>Numbers</h1>
        <label className="nav">
          <input type="checkbox" checked={tests ?? data?.include_tests ?? false} onChange={(e) => setTests(e.target.checked)} />{" "}
          Include test chats
        </label>
        <Link href="/">← Chats</Link>
      </header>
      <main className="numbers">
        {error && <p className="error">{error}</p>}
        {!data ? <p className="muted">Loading…</p> : <Figures data={data} />}
      </main>
    </>
  );
}

function Figures({ data }: { data: Numbers }) {
  const { contacted, contact } = data;
  const few = <strong className="few">Not enough data yet</strong>;
  const count = (n: number) => <strong>{n}</strong>;
  const share = data.rescued / contacted;
  const perRescue = data.ai_cost_inr / data.rescued;
  return (
    <>
      <p className="muted">
        {data.include_tests
          ? <strong>These figures include test chats, not only real customers.</strong>
          : "Real chats only, no test chats."}{" "}
        Counted from what is stored.
        {!contacted && !data.include_tests && " There are none yet. Tick “Include test chats”."}
      </p>

      <section className="cards">
        <div className="card"><h3>Contacted</h3>{count(contacted)}<span className="muted">first message sent</span></div>
        <div className="card"><h3>Resolved</h3>{count(data.resolved)}<span className="muted">booked, returned or opted out</span></div>
        <div className="card"><h3>Open</h3>{count(data.open)}<span className="muted">someone still has to act</span></div>
        <div className="card">
          <h3>Rescue agreed</h3>
          {contacted < ENOUGH ? few : <strong>{Math.round(share * 100)}%</strong>}
          <span className="muted">{data.rescued} of {contacted} have a delivery booked. Not yet delivered.</span>
        </div>
        <div className="card"><h3>Fixed, needs a slot</h3>{count(data.needs_slot)}<span className="muted">not counted as rescued</span></div>
        <div className="card"><h3>Opt-outs</h3>{count(data.opted_out)}</div>
        <div className="card"><h3>Taken over</h3>{count(data.taken_over)}<span className="muted">a person stepped in</span></div>
        <div className="card">
          <h3>Median time to resolve</h3>
          {data.timed < ENOUGH || data.median_minutes === null ? few
            : <strong>{duration(data.median_minutes)}</strong>}
          <span className="muted">from our first message. Chats counted: {data.timed}</span>
        </div>
        <div className="card">
          <h3>AI cost per rescue</h3>
          {data.rescued < ENOUGH ? few : <strong>₹{perRescue.toFixed(3)}</strong>}
          <span className="muted">
            Target: under ₹{TARGET}. ₹{data.ai_cost_inr.toFixed(3)} over {data.ai_calls} AI calls,
            at Gemini’s paid price and ₹{data.rupees_per_dollar} a dollar ({data.rate_date}).
            Not included: WhatsApp fees and hosting.
          </span>
        </div>
      </section>

      <section>
        <h3>First contact (pilot orders only, never test chats)</h3>
        {contact.orders
          ? <p>Contacted within 30 minutes: <strong>{contact.within_30} of {contact.daytime}</strong> daytime
              failures. Held overnight: <strong>{contact.held}</strong>.</p>
          : <p className="muted">No pilot orders yet.</p>}
      </section>

      <section>
        <h3>Failure reasons that customers dispute</h3>
        <p className="muted">What the customer says, not checked. Worth raising with the courier.</p>
        {data.reasons.length === 0 ? <p className="muted">Not enough data yet.</p> : (
          <div className="scroll">
            <table>
              <thead>
                <tr><th>Courier’s reason</th><th>Contacted</th><th>“Nobody called”</th>
                  <th>“Nobody came”</th><th>“I never refused”</th></tr>
              </thead>
              <tbody>
                {data.reasons.map((r) => (
                  <tr key={r.reason}>
                    <td>{REASONS[r.reason] ?? words(r.reason)}</td><td>{r.contacted}</td>
                    <td>{r.nobody_called}</td><td>{r.nobody_came}</td><td>{r.never_refused}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}

function duration(minutes: number): string {
  if (minutes < 1) return "under 1 min";
  if (minutes < 60) return `${Math.round(minutes)} min`;
  return `${(minutes / 60).toFixed(1)} hours`;
}
