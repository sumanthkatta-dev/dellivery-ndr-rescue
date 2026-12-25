# dellivery-ndr-rescue
Multilingual AI agent and ops console to rescue failed COD deliveries (NDR) for Dellivery - India AI Open 2026.

## Ops console

The chats: what each customer wrote, what we understood, what was written to the delivery system,
and what the AI cost. A person can take a chat over, reply, hand it back and mark its problem as
done. **Test chat** creates a sandbox order and lets you play the customer beside the ops view.

**Demo login:** name "sumanth" (or any name), password `demo123`. It shows only chats made with our own sandbox key, and can act only on test chats (5 per login, 30 a
day in total).

### Run it on your computer

Needs Docker, the backend's virtual environment, Node 20 or newer, and a `.env` file (see
`.env.example`). Use three PowerShell windows, each starting in the project folder.

```powershell
# 1: database and backend
docker compose up -d
backend\.venv\Scripts\python scripts\run_local.py

# 2: a few real sandbox chats to look at (once)
backend\.venv\Scripts\python scripts\local_demo.py

# 3: the console, at http://localhost:3000
cd frontend
npm install
npm run dev
```

### Deploy

- Railway: set `OPS_PASSWORD` (private, sees every chat), `DEMO_PASSWORD` and `TMS_API_KEY`.
- Vercel: project root `frontend/`, and `BACKEND_URL` set to the Railway address. Set
  `DEMO_PASSWORD` to the same value as on Railway to show **Try the demo** on the login page.
