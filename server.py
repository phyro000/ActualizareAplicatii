"""
Activitate 20 - Server pentru actualizarea aplicatiilor la distanta
Protocol: JSON peste TCP, terminat cu newline.
Continutul binar este transferat ca string base64 in campul "data".
"""

import socket
import threading
import json
import os
import hashlib
import base64
from datetime import datetime

HOST = "0.0.0.0"
PORT = 5000
APPS_DIR = "apps"
HISTORY_FILE = "download_history.json"
BUFFER_SIZE = 8192

state_lock = threading.Lock()
apps_metadata = {}
download_history = {}
clients_online = {}


def log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    print(f"[{ts}] [SERVER] {msg}", flush=True)


def load_history():
    global download_history
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                download_history = json.load(f)
            log(f"Istoric incarcat: {len(download_history)} clienti")
        except Exception as e:
            log(f"Eroare la incarcarea istoricului: {e}")
            download_history = {}
    else:
        download_history = {}


def save_history():
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(download_history, f, indent=2, ensure_ascii=False)
    except Exception as e:
        log(f"Eroare la salvarea istoricului: {e}")


def compute_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(BUFFER_SIZE), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_apps():
    """Scaneaza directorul apps/ si actualizeaza metadatele.
    Lista de aplicatii nu se modifica structural, doar versiunile cresc."""
    global apps_metadata
    if not os.path.isdir(APPS_DIR):
        os.makedirs(APPS_DIR, exist_ok=True)

    with state_lock:
        for fname in os.listdir(APPS_DIR):
            fpath = os.path.join(APPS_DIR, fname)
            if not os.path.isfile(fpath):
                continue
            new_hash = compute_hash(fpath)
            if fname not in apps_metadata:
                apps_metadata[fname] = {
                    "version": 1,
                    "hash": new_hash,
                    "path": fpath,
                    "size": os.path.getsize(fpath),
                    "updated_at": datetime.now().isoformat(timespec="seconds"),
                }
                log(f"Aplicatie inregistrata: {fname} v1")
            else:
                if apps_metadata[fname]["hash"] != new_hash:
                    apps_metadata[fname]["version"] += 1
                    apps_metadata[fname]["hash"] = new_hash
                    apps_metadata[fname]["size"] = os.path.getsize(fpath)
                    apps_metadata[fname]["updated_at"] = datetime.now().isoformat(timespec="seconds")
                    log(f"Versiune noua publicata: {fname} v{apps_metadata[fname]['version']}")


def send_msg(sock, obj):
    data = (json.dumps(obj) + "\n").encode("utf-8")
    sock.sendall(data)


def recv_msg(sock):
    """Citeste un mesaj JSON terminat cu newline."""
    buf = b""
    while True:
        chunk = sock.recv(BUFFER_SIZE)
        if not chunk:
            return None
        buf += chunk
        if b"\n" in buf:
            line, _, _ = buf.partition(b"\n")
            return json.loads(line.decode("utf-8"))


def handle_list_apps():
    scan_apps()
    with state_lock:
        apps = [
            {"name": n, "version": m["version"], "hash": m["hash"], "size": m["size"]}
            for n, m in apps_metadata.items()
        ]
    return {"status": "ok", "apps": apps}


def handle_download(client_id, app_name):
    with state_lock:
        if app_name not in apps_metadata:
            return {"status": "error", "message": f"Aplicatia '{app_name}' nu exista"}
        meta = apps_metadata[app_name].copy()

    try:
        with open(meta["path"], "rb") as f:
            binary = f.read()
        b64 = base64.b64encode(binary).decode("ascii")
    except Exception as e:
        return {"status": "error", "message": f"Eroare citire fisier: {e}"}

    with state_lock:
        download_history.setdefault(client_id, {})[app_name] = meta["version"]
        save_history()

    log(f"{client_id} a descarcat {app_name} v{meta['version']} ({len(binary)} bytes)")
    return {
        "status": "ok",
        "name": app_name,
        "version": meta["version"],
        "hash": meta["hash"],
        "size": len(binary),
        "data": b64,
    }


def handle_check_updates(client_id):
    """Returneaza lista de aplicatii pe care clientul le-a descarcat
    si pentru care exista pe server o versiune mai noua."""
    scan_apps()
    updates = []
    with state_lock:
        client_apps = download_history.get(client_id, {})
        for app_name, client_version in client_apps.items():
            if app_name in apps_metadata:
                server_version = apps_metadata[app_name]["version"]
                if server_version > client_version:
                    updates.append({
                        "name": app_name,
                        "version": server_version,
                        "hash": apps_metadata[app_name]["hash"],
                        "size": apps_metadata[app_name]["size"],
                    })
    return {"status": "ok", "updates": updates}


def handle_publish(app_name, b64_data):
    """Endpoint folosit de publish.py - suprascrie fisierul si rescaneaza."""
    try:
        raw = base64.b64decode(b64_data)
        os.makedirs(APPS_DIR, exist_ok=True)
        path = os.path.join(APPS_DIR, app_name)
        with open(path, "wb") as f:
            f.write(raw)
        scan_apps()
        with state_lock:
            v = apps_metadata[app_name]["version"]
        log(f"Publicare reusita: {app_name} v{v}")
        return {"status": "ok", "name": app_name, "version": v}
    except Exception as e:
        log(f"Publicare esuata pentru {app_name}: {e}")
        return {"status": "error", "message": str(e)}


def client_thread(conn, addr):
    client_id = None
    log(f"Conexiune noua de la {addr}")
    try:
        while True:
            msg = recv_msg(conn)
            if msg is None:
                break

            cmd = msg.get("command")
            client_id = msg.get("client_id", client_id)

            if client_id and client_id not in clients_online:
                clients_online[client_id] = conn
                log(f"Client identificat: {client_id}")

            log(f"[{client_id or addr}] -> {cmd}")

            if cmd == "list_apps":
                resp = handle_list_apps()
            elif cmd == "download_app":
                resp = handle_download(client_id, msg.get("name"))
            elif cmd == "check_updates":
                resp = handle_check_updates(client_id)
            elif cmd == "publish_version":
                resp = handle_publish(msg.get("name"), msg.get("data"))
            elif cmd == "ping":
                resp = {"status": "ok", "pong": True}
            else:
                resp = {"status": "error", "message": f"Comanda necunoscuta: {cmd}"}

            send_msg(conn, resp)

    except (ConnectionResetError, BrokenPipeError):
        log(f"Client {client_id or addr} deconectat brusc")
    except Exception as e:
        log(f"Eroare in thread-ul {client_id or addr}: {e}")
    finally:
        if client_id and clients_online.get(client_id) is conn:
            clients_online.pop(client_id, None)
        conn.close()
        log(f"Conexiune inchisa: {client_id or addr}")


def main():
    os.makedirs(APPS_DIR, exist_ok=True)
    load_history()
    scan_apps()

    if not apps_metadata:
        for name, content in [
            ("calc.exe", b"DEMO_CALC_v1_" + os.urandom(64)),
            ("notepad.exe", b"DEMO_NOTEPAD_v1_" + os.urandom(64)),
        ]:
            with open(os.path.join(APPS_DIR, name), "wb") as f:
                f.write(content)
        scan_apps()

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((HOST, PORT))
    s.listen(16)
    log(f"Server pornit pe {HOST}:{PORT}")
    log(f"Aplicatii disponibile: {list(apps_metadata.keys())}")

    try:
        while True:
            conn, addr = s.accept()
            t = threading.Thread(target=client_thread, args=(conn, addr), daemon=True)
            t.start()
    except KeyboardInterrupt:
        log("Server oprit de la tastatura")
    finally:
        s.close()


if __name__ == "__main__":
    main()
