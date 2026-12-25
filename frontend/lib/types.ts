export type ChatRow = {
  id: string;
  awb: string;
  reason_code: string;
  city: string | null;
  language: string | null;
  state: string;
  ops_label: string | null;
  dispute: string | null;
  last_message_at: string;
  last_sender: "customer" | "agent" | "human" | null;
  attention: boolean;
  owner: "agent" | "human";
  taken_over_by: string | null;
  is_test: boolean;
  is_pilot: boolean;
  contacted_after: number | null;
  held_overnight: boolean;
  outcome: string;
  why: string | null;
};

export type Contact = {
  orders: number;
  daytime: number;
  within_30: number;
  held: number;
  held_waiting: number;
  skipped: number;
};

export type ChatList = { role: "ops" | "demo"; name: string; contact: Contact; chats: ChatRow[] };

export type Understood = {
  day?: string;
  slot?: string;
  refused_days?: string[];
  refused_slots?: string[];
  request?: string;
  asked?: string[];
  answer?: "yes" | "no";
  noticed?: string[];
};

export type ChatDetail = {
  server_time: string;
  chat: Omit<ChatRow, "last_sender"> & {
    phone_last2: string | null;
    can_act: boolean;
    can_type: boolean;
    opted_out: boolean;
  };
  messages: {
    id: number;
    sender: "customer" | "agent" | "human";
    author: string | null;
    text: string;
    english: string | null;
    understood: Understood | null;
    read_by: string | null;
    created_at: string;
  }[];
  events: { id: number; event: string; detail: string; created_at: string }[];
  writes: {
    id: number;
    action: string;
    payload: Record<string, string>;
    status: string;
    tries: number;
    created_at: string;
  }[];
  ai_calls: {
    id: number;
    model: string;
    result: string;
    input_tokens: number;
    output_tokens: number;
    cost_usd: number;
    ms: number;
  }[];
};
