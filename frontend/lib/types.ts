export type ChatRow = {
  id: string;
  awb: string;
  reason_code: string;
  city: string | null;
  language: string | null;
  state: string;
  ops_label: string | null;
  last_message_at: string;
  last_sender: "customer" | "agent" | null;
  attention: boolean;
};

export type ChatList = { role: "ops" | "demo"; chats: ChatRow[] };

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
  chat: Omit<ChatRow, "last_sender"> & { phone_last2: string | null };
  messages: {
    id: number;
    sender: "customer" | "agent";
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
