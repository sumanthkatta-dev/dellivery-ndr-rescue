// Stored codes turned into words, and the colour each status gets. Every colour has a text label.
export type Tone = "good" | "warn" | "bad" | "info" | "quiet";

export const STATES: Record<string, [string, Tone]> = {
  new: ["New", "quiet"],
  waiting_for_customer: ["Waiting for customer", "info"],
  collecting_details: ["Collecting details", "info"],
  confirming: ["Confirming", "info"],
  writing: ["Saving", "warn"],
  resolved: ["Resolved", "good"],
  opted_out: ["Opted out", "quiet"],
  needs_ops: ["Needs ops", "bad"],
};

export const WRITES: Record<string, [string, Tone]> = {
  pending: ["Not sent yet", "warn"],
  unknown: ["Outcome unknown", "warn"],
  not_sent: ["Waiting to retry", "warn"],
  confirmed: ["Saved in TMS", "good"],
  rejected: ["Refused by TMS", "bad"],
  mismatch: ["TMS shows something else", "bad"],
  superseded: ["Replaced by a newer choice", "quiet"],
};

export const ACTIONS: Record<string, string> = {
  reattempt: "Book delivery",
  address_update: "Change address",
  prepaid: "Online payment",
  rto: "Return order",
  opt_out: "Stop messages",
};

export const REASONS: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: "Not reachable",
  FUTURE_DELIVERY_REQUESTED: "Asked for later",
  ADDRESS_ISSUE: "Address problem",
  COD_NOT_READY: "Cash not ready",
  CUSTOMER_REFUSED: "Refused",
};

export const LANGUAGES: Record<string, string> = {
  en: "English",
  hi: "Hindi",
  ta: "Tamil",
  hinglish: "Hinglish",
};

/** How long after the failed delivery the first message went out. */
export const COMPLAINTS: Record<string, string> = {
  delivered: "already received it",
  damaged: "product damaged",
  rude: "someone was rude",
  no_call: "nobody called",
  no_visit: "nobody came",
  not_refused: "never refused it",
  late: "delivery is late",
  service: "bad service",
};

export function contacted(minutes: number, held: boolean): string {
  const time = minutes < 120 ? `${minutes} min` : `${Math.floor(minutes / 60)} h ${minutes % 60} min`;
  return `${held ? "Held overnight. " : ""}Contacted ${time} after the failure`;
}

/** "some_code" becomes "Some code" when we have no nicer name. */
export function words(code: string): string {
  const text = code.replace(/_/g, " ").toLowerCase();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const IST = { timeZone: "Asia/Kolkata" } as const;

export function when(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    ...IST, day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
  });
}

export function day(iso: string): string {
  return new Date(`${iso}T12:00:00+05:30`).toLocaleDateString("en-IN", {
    ...IST, weekday: "short", day: "numeric", month: "short",
  });
}
