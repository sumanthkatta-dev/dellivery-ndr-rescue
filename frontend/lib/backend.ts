// Server side only. The browser talks to our own routes; these talk to FastAPI.
export const BACKEND = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
export const COOKIE = "ops_session";
