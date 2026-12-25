"use client";

import { FormEvent, useState } from "react";

export default function LoginForm({ demo }: { demo: boolean }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function send(url: string, body?: object) {
    setBusy(true);
    setError("");
    try {
      const reply = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: body && JSON.stringify(body),
      });
      if (reply.ok) return window.location.assign("/");
      setError((await reply.json()).error ?? "Could not log in.");
    } catch {
      setError("The server is not answering. Try again.");
    }
    setBusy(false);
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    send("/api/login", { name, password });
  }

  return (
    <main className="login">
      <form onSubmit={submit}>
        <h1>Dellivery NDR ops</h1>
        <p className="muted">Failed cash-on-delivery chats.</p>
        <label htmlFor="name">Your name</label>
        <input id="name" autoComplete="name" autoFocus required maxLength={60}
          value={name} onChange={(e) => setName(e.target.value)} />
        <label htmlFor="password">Password</label>
        <input id="password" type="password" autoComplete="current-password" required
          value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" disabled={busy}>{busy ? "Logging in…" : "Log in"}</button>
        {/* type="button": the empty name and password fields must not block it */}
        {demo && (
          <button type="button" className="demo" disabled={busy} onClick={() => send("/api/demo")}>
            Try the demo
          </button>
        )}
      </form>
    </main>
  );
}
