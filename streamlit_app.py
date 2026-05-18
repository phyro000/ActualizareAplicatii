"""
Streamlit GUI pentru clientul Activitate 20.
Ruleaza un singur client per sesiune, expune toate operatiile principale.
Lansare:  streamlit run streamlit_app.py
"""

import streamlit as st
import os
import time
import hashlib
from client import Client, DOWNLOAD_DIR, PENDING_DIR

st.set_page_config(page_title="Activitate 20 - Client", page_icon="📦", layout="wide")

if "client" not in st.session_state:
    st.session_state.client = None
if "log" not in st.session_state:
    st.session_state.log = []


def push_log(msg):
    ts = time.strftime("%H:%M:%S")
    st.session_state.log.insert(0, f"[{ts}] {msg}")
    st.session_state.log = st.session_state.log[:100]


st.title("📦 Activitate 20 - Client de actualizare")
st.caption("Conecteaza-te la serverul de aplicatii, descarca, urmareste update-uri automate.")

with st.sidebar:
    st.header("Conexiune")
    cid = st.text_input("Client ID", value="streamlit-1")
    host = st.text_input("Server host", value=os.environ.get("SERVER_HOST", "127.0.0.1"))
    port = st.number_input("Server port", value=int(os.environ.get("SERVER_PORT", 5000)), step=1)

    if st.session_state.client is None or not st.session_state.client.connected:
        if st.button("Conecteaza", type="primary", use_container_width=True):
            c = Client(client_id=cid)
            if c.connect(host=host, port=int(port)):
                st.session_state.client = c
                push_log(f"Conectat ca {cid}")
                st.rerun()
            else:
                st.error("Conectare esuata")
    else:
        st.success(f"Conectat ca {st.session_state.client.client_id}")
        if st.button("Deconecteaza", use_container_width=True):
            st.session_state.client.disconnect()
            st.session_state.client = None
            push_log("Deconectat")
            st.rerun()

    st.divider()
    auto_refresh = st.checkbox("Auto-refresh la 5s", value=True)

client = st.session_state.client

if client is None:
    st.info("Conecteaza-te la server din panoul lateral.")
    st.stop()

action_col1, action_col2, _ = st.columns([1, 1, 4])
if action_col1.button("🔄 Refresh"):
    pass
if action_col2.button("⚡ Verifica update-uri acum", type="primary"):
    updates = client.check_updates(verbose=True)
    push_log(f"Check manual: {len(updates)} update(uri)")
    st.rerun()

col1, col2 = st.columns([2, 1])

with col1:
    st.subheader("Aplicatii pe server")

    try:
        apps = client.list_apps()
    except Exception as e:
        st.error(f"Eroare: {e}")
        apps = []

    local_hashes = {}
    if os.path.isdir(DOWNLOAD_DIR):
        for f in os.listdir(DOWNLOAD_DIR):
            p = os.path.join(DOWNLOAD_DIR, f)
            try:
                with open(p, "rb") as fh:
                    local_hashes[f] = hashlib.sha256(fh.read()).hexdigest()
            except Exception:
                pass

    for app in apps:
        name = app["name"]
        local_hash = local_hashes.get(name)
        is_local = local_hash is not None
        is_outdated = is_local and local_hash != app["hash"]

        with st.container(border=True):
            cA, cB, cC, cD = st.columns([3, 1, 1, 1])
            server_hash_short = app['hash'][:8]
            local_hash_short = local_hash[:8] if local_hash else "-"
            cA.markdown(
                f"**{name}**  v{app['version']}  {app['size']} bytes  \n"
                f"server `{server_hash_short}`  local `{local_hash_short}`"
            )
            if not is_local:
                cB.markdown(":blue[NOU]")
            elif is_outdated:
                cB.markdown(":orange[UPDATE]")
            else:
                cB.markdown(":green[LA ZI]")

            running = name in client.running_apps
            cC.markdown(":red[RULANT]" if running else ":gray[OPRIT]")

            if cD.button("Download", key=f"dl-{name}"):
                ok = client.download_app(name)
                push_log(f"{'OK' if ok else 'BLOCAT->pending'} download {name}")
                st.rerun()

with col2:
    st.subheader("Aplicatii locale")
    local_versions = client.local_versions()
    if not local_versions:
        st.caption("(nimic descarcat)")
    for fname, h in local_versions.items():
        running = fname in client.running_apps
        with st.container(border=True):
            st.markdown(f"**{fname}**  `{h}`")
            new_state = st.toggle(
                "Rulanta",
                value=running,
                key=f"toggle-{fname}",
                help="Tine un handle exclusiv asupra fisierului - simuleaza un .exe in rulare.",
            )
            if new_state and not running:
                client.mark_running(fname)
                push_log(f"{fname} marcat rulant")
                st.rerun()
            elif not new_state and running:
                client.mark_stopped(fname)
                push_log(f"{fname} marcat oprit")
                st.rerun()

    st.subheader("Pending updates")
    pendings = os.listdir(PENDING_DIR) if os.path.isdir(PENDING_DIR) else []
    if not pendings:
        st.caption("(niciunul)")
    for p in pendings:
        st.markdown(f"⏳ **{p}** - asteapta deblocarea")

st.divider()
st.subheader("Activitate")
st.code("\n".join(st.session_state.log) or "(gol)", language="text")

if auto_refresh:
    time.sleep(5)
    st.rerun()