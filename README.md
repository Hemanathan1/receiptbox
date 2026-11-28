# ReceiptBox

Send receipt photos to Claude. Claude reads them and saves each one to ReceiptBox. A person reviews, edits and approves the entries, then exports a CSV for the accountant.

**There is no AI inside this app.** It has no AI keys and pays nothing for AI. Claude (on the customer's own plan) does the reading. ReceiptBox stays live, stores the data, and lets people check and fix it.

```
Customer -> Claude (reads the photo) -> MCP -> ReceiptBox (saves, review, edit, export)
```

## What Claude can do (MCP tools)

| Tool | What it does |
|---|---|
| `add_expenses` | Saves up to 50 receipts at once as "pending" |
| `add_expense` | Saves one receipt |
| `list_expenses` | Shows saved items, newest first |
| `get_summary` | Totals by currency and category, and how many wait for review |

## What a person can do (web app)

Sign up, log in, see all expenses and totals, edit any field, approve one or all, delete, and export CSV. Each person sees only their own data.

## Try it

Live app: `https://YOUR-APP.onrender.com`
Test login: `demo@receiptbox.app` / `YOUR-DEMO-PASSWORD`
MCP link: `https://YOUR-APP.onrender.com/mcp?token=YOUR-DEMO-TOKEN`

### Connect it to Claude

1. In Claude, open **Settings, then Connectors, then Add custom connector**.
2. Name: `ReceiptBox`. URL: the MCP link above. Leave sign-in fields empty.
3. Start a chat, attach receipt photos and write: "Add these receipts to ReceiptBox."
4. Open the live app, log in, and the items appear as pending.

If your Claude plan has no custom connector option, use Claude Desktop with this entry in its config file (needs Node.js; not tested here):

```json
{ "mcpServers": { "receiptbox": { "command": "npx", "args": ["mcp-remote", "https://YOUR-APP.onrender.com/mcp?token=YOUR-DEMO-TOKEN"] } } }
```

## Run it on your computer

```
python -m venv .venv
.venv\Scripts\activate          # PowerShell on Windows
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000. With no settings it uses a local SQLite file. To get the demo account locally, set `DEMO_EMAIL`, `DEMO_PASSWORD` and `DEMO_TOKEN` in your terminal before starting (see `.env.example`).

## Tests

```
pip install -r requirements-dev.txt
python -m pytest -v
```

17 tests cover validation, login, access control (nobody can open another person's data), editing, and CSV safety.
`tests/e2e_mcp.py` calls the real MCP endpoint with the official client against a running server.

## Deploy on Render (free)

1. Push this folder to a GitHub repo. Do not commit `.env` or any `.db` file.
2. Render: **New, then PostgreSQL** (free). Copy its **Internal Database URL**.
3. Render: **New, then Web Service**, connect the repo.
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Environment variables:
     - `PYTHON_VERSION` = `3.12.7`
     - `SECRET_KEY` = a long random string
     - `DATABASE_URL` = the Internal Database URL from step 2
     - `PUBLIC_URL` = your Render URL, such as `https://receiptbox-xxxx.onrender.com`
     - `DEMO_EMAIL`, `DEMO_PASSWORD`, `DEMO_TOKEN` = the reviewer login and a long random token
4. Open `/healthz`. It should say `ok`.

The free web service sleeps after idle time, so the first visit can take about a minute. Open the site yourself just before sharing it.

## Design choices and limits

- **Token in the connector URL.** It is simple and works with Claude's custom connector form. The cost is that the link is a secret, and server logs record it. A production version would use OAuth.
- **Amounts are stored as whole minor units** (paise or cents), so totals never drift by rounding.
- **Claude's output is checked.** The app validates amount, currency, date and category before saving, and rejects bad data with a clear error.
- **No receipt images are stored.** Only the extracted fields are. Storing images would need file storage and a privacy review.
- **Not handled yet:** duplicate detection, multiple currencies converted to one, team accounts and approval roles.
