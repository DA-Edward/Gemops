
# GemOps - Monday-like Boards in Streamlit
# Run: pip install -r requirements.txt && streamlit run app.py
import os
import json
import time
import uuid
import datetime as dt
from typing import Optional, List, Dict, Any

import streamlit as st
import pandas as pd
from sqlalchemy import create_engine, Column, String, Integer, Boolean, Date, DateTime, ForeignKey, Text, Float
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from sqlalchemy.types import JSON as SA_JSON
from dotenv import load_dotenv
import requests

# Optional: OpenAI (Responses API via HTTP); works without if no key
load_dotenv()

# -------------------------
# ENV
# -------------------------
DB_PATH = os.getenv("GEMOPS_DB_PATH", "sqlite:///gemops.db")
WEBHOOK_OUT_URL = os.getenv("WEBHOOK_OUT_URL", "")  # Zapier catch URL optional
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")  # change if needed

WHATSAPP_CONNECTOR = os.getenv("WHATSAPP_CONNECTOR", "timelines")  # "timelines" or "twilio"
TIMELINES_API_KEY = os.getenv("TIMELINES_API_KEY", "")
TIMELINES_BASE_URL = os.getenv("TIMELINES_BASE_URL", "https://api.timelines.ai/api")
TWILIO_SID = os.getenv("TWILIO_SID", "")
TWILIO_TOKEN = os.getenv("TWILIO_TOKEN", "")
TWILIO_WHATSAPP_FROM = os.getenv("TWILIO_WHATSAPP_FROM", "")  # e.g., 'whatsapp:+1415xxxxxxx'

FILES_DIR = "files"
os.makedirs(FILES_DIR, exist_ok=True)

# -------------------------
# DB
# -------------------------
engine = create_engine(DB_PATH, echo=False, future=True)
SessionLocal = sessionmaker(bind=engine)
Base = declarative_base()

class Board(Base):
    __tablename__ = "boards"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String, nullable=False)
    description = Column(Text, default="")
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    columns = relationship("ColumnDef", back_populates="board", cascade="all, delete-orphan")
    items = relationship("Item", back_populates="board", cascade="all, delete-orphan")

class ColumnDef(Base):
    __tablename__ = "columns"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    board_id = Column(String, ForeignKey("boards.id"), nullable=False)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False)  # text, number, status, tags, people, date, timeline, checkbox, link, file, button, formula, relation, rollup
    options = Column(SA_JSON, default={})  # e.g., picklist options, validators, colors
    position = Column(Integer, default=0)
    board = relationship("Board", back_populates="columns")

class Item(Base):
    __tablename__ = "items"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    board_id = Column(String, ForeignKey("boards.id"), nullable=False)
    title = Column(String, default="")
    created_by = Column(String, default="")
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    parent_item_id = Column(String, ForeignKey("items.id"), nullable=True)  # subitems
    board = relationship("Board", back_populates="items")
    cells = relationship("Cell", back_populates="item", cascade="all, delete-orphan")
    updates = relationship("Update", back_populates="item", cascade="all, delete-orphan")
    relations_from = relationship("Relation", back_populates="from_item", foreign_keys='Relation.from_item_id', cascade="all, delete-orphan")

class Cell(Base):
    __tablename__ = "cells"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    item_id = Column(String, ForeignKey("items.id"), nullable=False)
    column_id = Column(String, ForeignKey("columns.id"), nullable=False)
    value = Column(SA_JSON, default=None)  # typed data per column
    item = relationship("Item", back_populates="cells")
    column = relationship("ColumnDef")

class Relation(Base):
    __tablename__ = "relations"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    from_item_id = Column(String, ForeignKey("items.id"), nullable=False)
    to_board_id = Column(String, ForeignKey("boards.id"), nullable=False)
    to_item_id = Column(String, ForeignKey("items.id"), nullable=False)
    from_item = relationship("Item", foreign_keys=[from_item_id])

class Update(Base):
    __tablename__ = "updates"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    board_id = Column(String, ForeignKey("boards.id"), nullable=False)
    item_id = Column(String, ForeignKey("items.id"), nullable=False)
    user_id = Column(String, default="system")
    type = Column(String, default="comment")  # comment, ai_summary, automation, integration
    content = Column(Text, default="")
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    item = relationship("Item", back_populates="updates")

class Automation(Base):
    __tablename__ = "automations"
    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    board_id = Column(String, ForeignKey("boards.id"), nullable=False)
    name = Column(String, nullable=False)
    trigger = Column(SA_JSON, default={})  # e.g., {"on": "item_updated", "field": "Stage"} or {"on":"date_due","days_before":3,"field":"Ship by"}
    conditions = Column(SA_JSON, default=[])  # list of {"field","op","value"}
    actions = Column(SA_JSON, default=[])     # list of {"type":..., ...}
    enabled = Column(Boolean, default=True)

Base.metadata.create_all(bind=engine)

def db():
    return SessionLocal()

# -------------------------
# Helpers
# -------------------------
def col_by_name(board: Board, name: str) -> Optional[ColumnDef]:
    for c in sorted(board.columns, key=lambda x: x.position):
        if c.name == name:
            return c
    return None

def get_cell_value(item: Item, col: ColumnDef):
    for c in item.cells:
        if c.column_id == col.id:
            return c.value
    return None

def set_cell_value(sess, item: Item, col: ColumnDef, value: Any):
    for c in item.cells:
        if c.column_id == col.id:
            c.value = value
            return
    sess.add(Cell(item_id=item.id, column_id=col.id, value=value))

def post_webhook(event: Dict[str, Any]):
    if not WEBHOOK_OUT_URL:
        return
    try:
        requests.post(WEBHOOK_OUT_URL, json=event, timeout=6)
    except Exception as e:
        print("Webhook error:", e)

def send_whatsapp(phone: str, message: str) -> Dict[str, Any]:
    if WHATSAPP_CONNECTOR == "timelines":
        if not TIMELINES_API_KEY:
            return {"ok": False, "error": "Missing TIMELINES_API_KEY"}
        url = f"{TIMELINES_BASE_URL}/messages/send"
        headers = {"Authorization": f"Bearer {TIMELINES_API_KEY}", "Content-Type": "application/json"}
        payload = {"phone": phone, "message": message}
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=10)
            return {"ok": r.status_code < 300, "status": r.status_code, "body": r.text}
        except Exception as e:
            return {"ok": False, "error": str(e)}
    else:
        # Twilio
        if not (TWILIO_SID and TWILIO_TOKEN and TWILIO_WHATSAPP_FROM):
            return {"ok": False, "error": "Missing Twilio credentials"}
        to = f"whatsapp:{phone}" if not phone.startswith("whatsapp:") else phone
        url = f"https://api.twilio.com/2010-04-01/Accounts/{TWILIO_SID}/Messages.json"
        data = {"From": TWILIO_WHATSAPP_FROM, "To": to, "Body": message}
        try:
            r = requests.post(url, data=data, auth=(TWILIO_SID, TWILIO_TOKEN), timeout=10)
            return {"ok": r.status_code < 300, "status": r.status_code, "body": r.text}
        except Exception as e:
            return {"ok": False, "error": str(e)}

def ai_call(prompt: str) -> str:
    if not OPENAI_API_KEY:
        return "⚠️ (AI disabled)"
    try:
        url = "https://api.openai.com/v1/responses"
        headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
        payload = {"model": AI_MODEL, "input": prompt}
        r = requests.post(url, headers=headers, json=payload, timeout=25)
        if r.status_code >= 300:
            return f"(AI error {r.status_code}) {r.text}"
        data = r.json()
        out = data.get("output", [])
        if out and isinstance(out, list):
            for block in out:
                c = block.get("content")
                if isinstance(c, list) and c and "text" in c[0]:
                    return c[0]["text"]
        return "(No AI text)"
    except Exception as e:
        return f"(AI exception) {e}"

def ai_summarize_updates(sess, item: Item) -> str:
    texts = [u.content for u in sess.query(Update).filter_by(item_id=item.id).order_by(Update.created_at.desc()).limit(8).all()][::-1]
    body = "\n\n".join(texts) or "(no updates)"
    prompt = f"Summarize the following CRM updates as exactly 3 concise bullet points:\n\n{body}\n"
    return ai_call(prompt)

def ai_followup(record: Dict[str, Any]) -> str:
    prompt = f"""Write a short, polite WhatsApp follow-up for this record.
Use 1-2 sentences, friendly but professional, with a clear next step.
Context (JSON): {json.dumps(record)}"""
    return ai_call(prompt)

# -------------------------
# Automations
# -------------------------
def match_conditions(item_payload: Dict[str, Any], conditions: List[Dict[str, Any]]) -> bool:
    for cond in conditions or []:
        field = cond.get("field")
        op = cond.get("op", "=")
        val = cond.get("value")
        got = item_payload.get("cells", {}).get(field)
        if op == "=" and not (got == val): return False
        if op == "!=" and not (got != val): return False
        if op == ">" and not (float(got or 0) > float(val)): return False
        if op == "<" and not (float(got or 0) < float(val)): return False
        if op == "contains" and not (str(val) in str(got)): return False
    return True

def run_actions(sess, board: Board, item: Item, actions: List[Dict[str, Any]], item_payload: Dict[str, Any]) -> List[str]:
    logs = []
    for act in actions or []:
        kind = act.get("type")
        if kind == "update_field":
            field = act.get("field")
            new_val = act.get("value")
            col = col_by_name(board, field)
            if col:
                set_cell_value(sess, item, col, new_val)
                logs.append(f"Updated {field} -> {new_val}")
        elif kind == "send_whatsapp":
            phone_field = act.get("phone_field", "Phone")
            msg_tmpl = act.get("message", "Hello from GemOps.")
            phone = item_payload.get("cells", {}).get(phone_field, "")
            msg = msg_tmpl.format(**item_payload.get("cells", {}))
            resp = send_whatsapp(phone, msg)
            logs.append(f"WhatsApp: {resp}")
        elif kind == "webhook":
            url = act.get("url") or WEBHOOK_OUT_URL
            payload = {"event":"automation", "boardId": board.id, "itemId": item.id, "action": act, "snapshot": item_payload}
            try:
                r = requests.post(url, json=payload, timeout=8)
                logs.append(f"Webhook status {r.status_code}")
            except Exception as e:
                logs.append(f"Webhook error {e}")
        elif kind == "create_subitem":
            sub = Item(board_id=board.id, title=act.get("title","Subitem"), parent_item_id=item.id)
            sess.add(sub); sess.flush()
            logs.append(f"Created subitem {sub.id}")
        elif kind == "generate_doc":
            body = act.get("body_template","Proposal for {Title}\n\nAmount: {Amount}")
            body_filled = body.format(**item_payload.get("cells", {}))
            fname = f"{FILES_DIR}/doc_{item.id}_{int(time.time())}.md"
            with open(fname,"w") as f: f.write(body_filled)
            logs.append(f"Doc saved {fname}")
        else:
            logs.append(f"Unknown action {kind}")
    if logs:
        sess.add(Update(board_id=board.id, item_id=item.id, type="automation", content="\n".join([str(x) for x in logs])))
    return logs

def fire_automations(sess, board: Board, item: Item, event: str, changed_fields: List[str]):
    cells_map = {}
    for c in item.cells:
        cc = sess.query(ColumnDef).get(c.column_id)
        cells_map[cc.name] = c.value
    payload = {"boardId": board.id, "itemId": item.id, "title": item.title, "cells": cells_map, "event": event, "changed": changed_fields}
    if WEBHOOK_OUT_URL:
        try:
            requests.post(WEBHOOK_OUT_URL, json={"event": event, "boardId": board.id, "itemId": item.id, "changedFields": changed_fields, "snapshot": payload}, timeout=6)
        except Exception as e:
            print("Webhook err:", e)
    autos = sess.query(Automation).filter_by(board_id=board.id, enabled=True).all()
    for auto in autos:
        trig = auto.trigger or {}
        if trig.get("on") == "item_created" and event == "item_created":
            if match_conditions(payload, auto.conditions):
                run_actions(sess, board, item, auto.actions, payload)
        if trig.get("on") == "item_updated" and event == "item_updated":
            field = trig.get("field")
            if (not field) or (field in changed_fields):
                if match_conditions(payload, auto.conditions):
                    run_actions(sess, board, item, auto.actions, payload)

# -------------------------
# UI Helpers
# -------------------------
st.set_page_config(page_title="GemOps", layout="wide")

def sidebar_settings():
    st.sidebar.header("Settings")
    st.sidebar.write("WhatsApp connector:", WHATSAPP_CONNECTOR)
    if WHATSAPP_CONNECTOR == "timelines":
        st.sidebar.write("Timelines API Key set?" , bool(TIMELINES_API_KEY))
    else:
        st.sidebar.write("Twilio From:", TWILIO_WHATSAPP_FROM)
    st.sidebar.write("Webhook Out set?", bool(WEBHOOK_OUT_URL))
    st.sidebar.write("AI model:", AI_MODEL)
    st.sidebar.markdown("---")
    if st.sidebar.button("Load Sample Data"):
        seed_sample()
        st.sidebar.success("Sample data loaded.")

def list_boards(sess):
    boards = sess.query(Board).order_by(Board.created_at.desc()).all()
    with st.expander("Boards", expanded=True):
        cols = st.columns([3,1])
        with cols[0]:
            for b in boards:
                if st.button(f"📋 {b.name}", key=f"boardbtn_{b.id}"):
                    st.session_state["board_id"] = b.id
        with cols[1]:
            if st.button("＋ New Board"):
                st.session_state["new_board"] = True

def create_board(sess):
    st.subheader("Create Board")
    name = st.text_input("Board name")
    desc = st.text_area("Description")
    if st.button("Create"):
        b = Board(name=name or "Untitled", description=desc or "")
        sess.add(b); sess.commit()
        st.success("Board created.")
        st.session_state.pop("new_board", None)
        st.session_state["board_id"] = b.id

def render_item_editor(sess, b: Board, it: Item):
    changed_fields = []
    st.markdown(f"##### {it.title}  `#{it.id[:8]}`")
    # Title edit
    new_title = st.text_input("Title", value=it.title, key=f"title_{it.id}")
    if new_title != it.title:
        it.title = new_title
        changed_fields.append("Title")

    for col in sorted(b.columns, key=lambda x: x.position):
        st.write(f"**{col.name}** ({col.type})")
        current = get_cell_value(it, col)
        new_val = current

        if col.type in ["text","link","people","status","tags"]:
            if col.type == "status":
                opts = (col.options or {}).get("choices", ["New","In Progress","Done"])
                default = opts.index(current) if current in opts else 0
                new_val = st.selectbox(f"{col.name}", options=opts, index=default, key=f"{it.id}_{col.id}_status")
            elif col.type == "tags":
                opts = (col.options or {}).get("choices", ["High","Medium","Low"])
                new_val = st.multiselect(f"{col.name}", options=opts, default=current or [], key=f"{it.id}_{col.id}_tags")
            else:
                new_val = st.text_input(f"{col.name}", value=current or "", key=f"{it.id}_{col.id}_text")
        elif col.type == "number":
            new_val = st.number_input(f"{col.name}", value=float(current or 0.0), step=1.0, key=f"{it.id}_{col.id}_num")
        elif col.type == "checkbox":
            new_val = st.checkbox(f"{col.name}", value=bool(current) if current is not None else False, key=f"{it.id}_{col.id}_chk")
        elif col.type == "date":
            v = pd.to_datetime(current).date() if current else None
            new_val_date = st.date_input(f"{col.name}", value=v, key=f"{it.id}_{col.id}_date")
            new_val = new_val_date.isoformat() if new_val_date else None
        elif col.type == "timeline":
            start = pd.to_datetime((current or {}).get("start")).date() if current and current.get("start") else dt.date.today()
            end = pd.to_datetime((current or {}).get("end")).date() if current and current.get("end") else dt.date.today()
            start_v = st.date_input(f"{col.name} start", value=start, key=f"{it.id}_{col.id}_t1")
            end_v = st.date_input(f"{col.name} end", value=end, key=f"{it.id}_{col.id}_t2")
            new_val = {"start": start_v.isoformat(), "end": end_v.isoformat()}
        elif col.type == "file":
            f = st.file_uploader(f"{col.name}", key=f"{it.id}_{col.id}_file")
            if f is not None:
                path = os.path.join("files", f"{it.id}_{col.id}_{f.name}")
                with open(path, "wb") as out:
                    out.write(f.read())
                new_val = {"name": f.name, "path": path}
                st.success(f"Uploaded to {path}")
            elif current:
                st.code(str(current))
        elif col.type == "button":
            label = (col.options or {}).get("label","Run")
            if st.button(f"{label}", key=f"btn_{it.id}_{col.id}"):
                auto_name = (col.options or {}).get("automation_name")
                if auto_name:
                    autos = sess.query(Automation).filter_by(board_id=b.id, name=auto_name, enabled=True).all()
                    cells_map = {}
                    for c in it.cells:
                        cc = sess.query(ColumnDef).get(c.column_id)
                        cells_map[cc.name] = c.value
                    payload = {"boardId": b.id, "itemId": it.id, "title": it.title, "cells": cells_map}
                    for a in autos:
                        run_actions(sess, b, it, a.actions, payload)
                    sess.commit()
                    st.success(f"Triggered automation: {auto_name}")
                else:
                    st.info("No automation linked.")
        elif col.type == "formula":
            expr = (col.options or {}).get("expr","")
            if expr:
                ctx = {}
                for c in it.cells:
                    cc = sess.query(ColumnDef).get(c.column_id)
                    ctx[cc.name] = c.value
                try:
                    expr_eval = expr
                    for k,v in ctx.items():
                        if isinstance(v,(int,float)) or (isinstance(v,str) and (v.replace('.','',1).isdigit())):
                            expr_eval = expr_eval.replace(f"[{k}]", str(v))
                    computed = eval(expr_eval, {"__builtins__":{}})
                    new_val = computed
                    st.code(f"{expr} = {computed}")
                except Exception as e:
                    st.warning(f"Formula error: {e}")
            else:
                st.info("Configure formula in column options.")
        elif col.type == "relation":
            to_board_name = (col.options or {}).get("to_board")
            to_board = sess.query(Board).filter_by(name=to_board_name).first() if to_board_name else None
            if to_board:
                to_items = sess.query(Item).filter_by(board_id=to_board.id).all()
                opts = {it2.title: it2.id for it2 in to_items} or {"(none)": ""}
                current_id = (current or {}).get("id", "")
                titles = list(opts.keys())
                idx = titles.index([k for k,v in opts.items() if v == current_id][0]) if current_id in opts.values() else 0
                pick = st.selectbox(f"{col.name} (→ {to_board.name})", options=titles, index=idx, key=f"{it.id}_{col.id}_rel")
                new_val = {"id": opts[pick], "title": pick}
            else:
                st.info("Set 'to_board' in column options.")

        if new_val != current and col.type not in ["button","formula"]:
            set_cell_value(sess, it, col, new_val)
            changed_fields.append(col.name)

    st.markdown("**Updates**")
    new_update = st.text_area("Add update (notes/emails/etc.)", key=f"upd_{it.id}")
    c1,c2,c3,c4 = st.columns(4)
    with c1:
        if st.button("Add Update", key=f"add_upd_{it.id}"):
            sess.add(Update(board_id=b.id, item_id=it.id, type="comment", content=new_update or ""))
            sess.commit(); st.success("Added update.")
    with c2:
        if st.button("AI Summarize", key=f"sum_{it.id}"):
            summary = ai_summarize_updates(sess, it)
            sess.add(Update(board_id=b.id, item_id=it.id, type="ai_summary", content=summary))
            sess.commit(); st.success("Summary added.")
    with c3:
        if st.button("AI Follow-up Draft", key=f"dr_{it.id}"):
            ctx = {"title": it.title}
            for c in it.cells:
                cc = sess.query(ColumnDef).get(c.column_id)
                ctx[cc.name] = c.value
            draft = ai_followup(ctx)
            sess.add(Update(board_id=b.id, item_id=it.id, type="ai_summary", content=draft))
            sess.commit(); st.success("Draft added.")
    with c4:
        if st.button("Delete Item", key=f"del_{it.id}"):
            # naive delete
            sess.delete(it); sess.commit()
            st.warning("Item deleted. Refresh to update view.")
            return [], True  # no further processing

    if changed_fields:
        sess.commit()
        fire_automations(sess, b, it, "item_updated", changed_fields)
    return changed_fields, False

def board_view(sess, bid: str):
    b = sess.query(Board).get(bid)
    if not b:
        st.warning("Board not found."); return
    st.header(f"📋 {b.name}")
    st.caption(b.description or "")

    tabs = st.tabs(["Items", "Columns", "Automations", "Updates"])

    # Items tab
    with tabs[0]:
        st.subheader("Items")
        with st.form("new_item"):
            title = st.text_input("Title", "")
            submitted = st.form_submit_button("Add Item")
        if submitted:
            it = Item(board_id=b.id, title=title or "Untitled")
            sess.add(it); sess.flush()
            sess.add(Update(board_id=b.id, item_id=it.id, type="comment", content="Item created"))
            sess.commit()
            fire_automations(sess, b, it, "item_created", [])
            st.experimental_rerun()

        items = sess.query(Item).filter_by(board_id=b.id, parent_item_id=None).order_by(Item.created_at.desc()).all()
        if not items:
            st.info("No items yet. Create one above.")
        for it in items:
            with st.expander(f"{it.title}  •  {it.id[:8]}", expanded=False):
                changed, deleted = render_item_editor(sess, b, it)
                if deleted:
                    break  # stop rendering further

    # Columns tab
    with tabs[1]:
        st.subheader("Columns")
        df = pd.DataFrame([{"name": c.name, "type": c.type, "position": c.position, "options": json.dumps(c.options)} for c in sorted(b.columns, key=lambda x: x.position)])
        st.dataframe(df, use_container_width=True)
        with st.form("new_col"):
            name = st.text_input("Name")
            ctype = st.selectbox("Type", ["text","number","status","tags","people","date","timeline","checkbox","link","file","button","formula","relation","rollup"])
            opts = st.text_area("Options (JSON)", value='{}', help='{"choices":["New","In Progress","Done"], "label":"Trigger", "automation_name":"ShipNotify", "expr":"[Amount]*0.07", "to_board":"Orders"}')
            pos = st.number_input("Position", value=0, step=1)
            sub = st.form_submit_button("Add Column")
        if sub:
            try:
                options = json.loads(opts or "{}")
            except Exception:
                options = {}
            sess.add(ColumnDef(board_id=b.id, name=name or "New", type=ctype, options=options, position=int(pos)))
            sess.commit(); st.success("Column added."); st.experimental_rerun()

    # Automations tab
    with tabs[2]:
        st.subheader("Automations")
        autos = sess.query(Automation).filter_by(board_id=b.id).all()
        if autos:
            st.write(pd.DataFrame([{"name":a.name, "enabled":a.enabled, "trigger":json.dumps(a.trigger), "conditions":json.dumps(a.conditions), "actions":json.dumps(a.actions)} for a in autos]))
        with st.form("new_auto"):
            aname = st.text_input("Name", value="Notify on Ship")
            trig_json = st.text_area("Trigger JSON", value='{"on":"item_updated","field":"Stage"}')
            cond_json = st.text_area("Conditions JSON", value='[{"field":"Stage","op":"=","value":"Shipped"}]')
            act_json = st.text_area("Actions JSON", value='[{"type":"send_whatsapp","phone_field":"Phone","message":"Order for {Title} is shipped."}]')
            enabled = st.checkbox("Enabled", value=True)
            suba = st.form_submit_button("Add Automation")
        if suba:
            try:
                trig = json.loads(trig_json or "{}")
                cond = json.loads(cond_json or "[]")
                acts = json.loads(act_json or "[]")
            except Exception as e:
                st.error(f"JSON error: {e}")
            else:
                sess.add(Automation(board_id=b.id, name=aname, trigger=trig, conditions=cond, actions=acts, enabled=enabled))
                sess.commit(); st.success("Automation added."); st.experimental_rerun()

    # Updates tab
    with tabs[3]:
        st.subheader("Recent Updates")
        ups = sess.query(Update).join(Item, Update.item_id==Item.id).filter(Update.board_id==b.id).order_by(Update.created_at.desc()).limit(50).all()
        rows = []
        for u in ups:
            rows.append({"when": u.created_at, "item": u.item.title if u.item else "-", "type": u.type, "content": u.content})
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
        else:
            st.info("No updates yet.")

def seed_sample():
    s = db()
    if s.query(Board).first():
        return
    # Create 2 boards
    leads = Board(name="Leads", description="Leads intake and triage")
    sales = Board(name="Sales", description="Sales pipeline")
    s.add_all([leads, sales]); s.flush()

    # Leads columns
    s.add_all([
        ColumnDef(board_id=leads.id, name="Name", type="text", position=1),
        ColumnDef(board_id=leads.id, name="Phone", type="text", position=2),
        ColumnDef(board_id=leads.id, name="Email", type="text", position=3),
        ColumnDef(board_id=leads.id, name="Stage", type="status", options={"choices":["New","Contacted","Qualified","Won","Lost"]}, position=4),
        ColumnDef(board_id=leads.id, name="Priority", type="tags", options={"choices":["High","Medium","Low"]}, position=5),
        ColumnDef(board_id=leads.id, name="Follow-up", type="date", position=6),
        ColumnDef(board_id=leads.id, name="WhatsApp", type="button", options={"label":"Send WA","automation_name":"WA Followup"}, position=7),
    ])

    # Sales columns
    s.add_all([
        ColumnDef(board_id=sales.id, name="Client", type="text", position=1),
        ColumnDef(board_id=sales.id, name="Phone", type="text", position=2),
        ColumnDef(board_id=sales.id, name="Stage", type="status", options={"choices":["New","In Progress","Shipped","Completed"]}, position=3),
        ColumnDef(board_id=sales.id, name="Amount", type="number", position=4),
        ColumnDef(board_id=sales.id, name="GST", type="formula", options={"expr":"[Amount]*0.09"}, position=5),
        ColumnDef(board_id=sales.id, name="Ship by", type="date", position=6),
        ColumnDef(board_id=sales.id, name="Lead", type="relation", options={"to_board":"Leads"}, position=7),
        ColumnDef(board_id=sales.id, name="Notify", type="button", options={"label":"Notify","automation_name":"Ship Notify"}, position=8),
    ])

    # Sample items
    l1 = Item(board_id=leads.id, title="Shaun")
    s.add(l1); s.flush()
    # set cells
    def sv(item, colname, val):
        col = s.query(ColumnDef).filter_by(board_id=item.board_id, name=colname).first()
        s.add(Cell(item_id=item.id, column_id=col.id, value=val))
    sv(l1, "Phone", "+6599990000")
    sv(l1, "Email", "shaun@example.com")
    sv(l1, "Stage", "New")
    sv(l1, "Priority", ["High"])

    it = Item(board_id=sales.id, title="Order 1001")
    s.add(it); s.flush()
    sv(it, "Client", "Shaun")
    sv(it, "Phone", "+6599990000")
    sv(it, "Stage", "In Progress")
    sv(it, "Amount", 2500)

    # Automations
    s.add_all([
        Automation(board_id=leads.id, name="WA Followup",
                   trigger={"on":"item_updated","field":"Stage"},
                   conditions=[{"field":"Stage","op":"=","value":"Contacted"}],
                   actions=[{"type":"send_whatsapp","phone_field":"Phone","message":"Hi {Name}, thanks for booking with us!"}],
                   enabled=True),
        Automation(board_id=sales.id, name="Ship Notify",
                   trigger={"on":"item_updated","field":"Stage"},
                   conditions=[{"field":"Stage","op":"=","value":"Shipped"}],
                   actions=[{"type":"send_whatsapp","phone_field":"Phone","message":"Your order {Title} has been shipped."}],
                   enabled=True),
    ])

    s.commit(); s.close()

# -------------------------
# App Layout
# -------------------------
def main():
    sidebar_settings()
    s = db()
    if not s.query(Board).first():
        seed_sample()

    st.title("GemOps — Monday-like Boards")
    st.caption("Boards, columns, automations, WhatsApp, and AI built into a simple Streamlit app.")

    list_boards(s)
    if st.session_state.get("new_board"):
        create_board(s)
        return

    bid = st.session_state.get("board_id")
    if bid:
        board_view(s, bid)
    else:
        st.info("Pick a board on the left, or click “＋ New Board”.")

if __name__ == "__main__":
    main()
