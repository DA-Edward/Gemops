import streamlit as st

st.set_page_config(page_title="GemOps", layout="wide")
st.title("GemOps - Monday.com-like Board System")
st.info("This is a starter skeleton. Full CRUD, automations, and integrations to be added here.")

# Example: Show boards
if "boards" not in st.session_state:
    st.session_state.boards = [{"name": "Sales Board", "description": "Track leads and orders"}]

for board in st.session_state.boards:
    st.subheader(board["name"])
    st.caption(board["description"])
