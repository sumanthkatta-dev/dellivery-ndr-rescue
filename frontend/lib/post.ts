/** One action on the server. Returns what to tell the person if it failed, else null.
 *  Never retried: the server may already have done it. */
export async function post(path: string, body?: unknown): Promise<{ error: string | null; data?: any }> {
  try {
    const reply = await fetch(`/api/ops/${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: body ? JSON.stringify(body) : undefined,
    });
    if (reply.status === 401) window.location.assign("/login");
    const data = await reply.json().catch(() => ({}));
    if (reply.ok) return { error: null, data };
    return { error: typeof data.detail === "string" ? data.detail : data.error ?? "That did not work." };
  } catch {
    return { error: "Cannot reach the server. Check the chat before trying again." };
  }
}
