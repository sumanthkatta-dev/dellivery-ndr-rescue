import { connection } from "next/server";
import LoginForm from "./LoginForm";

export default async function Login() {
  await connection(); // read the setting on each visit, not once at build time
  // Only yes or no goes to the browser, never the password.
  return <LoginForm demo={Boolean(process.env.DEMO_PASSWORD)} />;
}
