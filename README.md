# GemOps - Monday.com-like in Streamlit

## Features
- Board and column management
- Items with multiple column types (text, number, status, date, file, etc.)
- Automations (trigger on item creation/update, run actions)
- Integrations:
  - WhatsApp via Timelines.ai or Twilio
  - AI summaries and drafts via OpenAI
  - Outbound webhooks for Zapier/SimplyBook/etc.

## Requirements
- Python 3.9+
- `pip install streamlit sqlalchemy pandas python-dotenv requests pydantic`

## Run
```
streamlit run app.py
```

## Environment Variables (.env)
- `GEMOPS_DB_PATH` = e.g. `sqlite:///gemops.db`
- `OPENAI_API_KEY` = your OpenAI API key
- `AI_MODEL` = e.g. `gpt-4o-mini`
- `WHATSAPP_CONNECTOR` = `timelines` or `twilio`
- Timelines: `TIMELINES_API_KEY`, `TIMELINES_BASE_URL`
- Twilio: `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_WHATSAPP_FROM`
- `WEBHOOK_OUT_URL` = Zapier catch hook or similar
