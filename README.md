# GemOps (Streamlit) — Monday.com‑style Boards with AI + WhatsApp

A self‑hostable starter that gives you:
- Boards with custom columns (status, number, date, button, formula, relation, etc.)
- Items with inline editing + updates log
- Automations (WHEN item changed → IF conditions → THEN actions)
- WhatsApp send via **TimelinesAI** or **Twilio**
- AI **Summaries** & **Follow‑up drafts** via **OpenAI Responses API**
- Outbound webhooks (Zapier, Make, n8n) via `WEBHOOK_OUT_URL`

> ⚠️ This is a lightweight starter for learning and quick trials. Tweak as you go.

## Quick Start
1) Unzip and `cd` into the folder  
2) Create a virtualenv (optional) and install:
```
pip install -r requirements.txt
```
3) Copy `.env.example` to `.env` and fill your keys (optional for AI/WhatsApp):
```
cp .env.example .env
```
4) Run:
```
streamlit run app.py
```
5) In the sidebar, click **Load Sample Data** to seed demo boards (Leads, Sales).

## Environment (.env)
```
GEMOPS_DB_PATH=sqlite:///gemops.db
OPENAI_API_KEY=sk-...
AI_MODEL=gpt-4o-mini
WHATSAPP_CONNECTOR=timelines   # or twilio
TIMELINES_API_KEY=...
TIMELINES_BASE_URL=https://api.timelines.ai/api
TWILIO_SID=AC...
TWILIO_TOKEN=...
TWILIO_WHATSAPP_FROM=whatsapp:+1415...
WEBHOOK_OUT_URL=https://hooks.zapier.com/hooks/catch/...
```

## Column Types (implemented)
- `text`, `number`, `status` (picklist), `tags` (multi-select), `people` (text), `date`, `timeline`, `checkbox`, `link`, `file`, `button`, `formula`, `relation`  
- **Formula** uses a very small evaluator: write expressions like `[Amount]*0.09`.  
- **Relation** lets you link to an item on another board (by title).

## Automations
Create an automation in the **Automations** tab with JSON fields:
- **Trigger**: `{"on":"item_updated","field":"Stage"}` or `{"on":"item_created"}`
- **Conditions**: `[{"field":"Stage","op":"=","value":"Shipped"}]`
- **Actions** (examples):
  - `{"type":"update_field","field":"Stage","value":"Completed"}`
  - `{"type":"send_whatsapp","phone_field":"Phone","message":"Your order {Title} shipped."}`
  - `{"type":"webhook","url":"https://hooks.zapier.com/..."}`
  - `{"type":"create_subitem","title":"Follow up"}`
  - `{"type":"generate_doc","body_template":"Proposal for {Title}..."}`

> Every item create/update also posts a compact JSON to `WEBHOOK_OUT_URL` if set.

## AI
- **AI Summarize**: collects recent updates and writes a 3-bullet summary.  
- **AI Follow-up**: drafts a short WhatsApp/email text based on the record context.

## WhatsApp
- Choose **TimelinesAI** (simpler) or **Twilio WhatsApp** in `.env`.  
- Buttons and automations use the currently active connector.

## Notes
- This app uses SQLite (`gemops.db`) by default for simplicity.  
- For production, migrate to Postgres and add auth/permissions.
