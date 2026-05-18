"""
Activitate 20 - Client CLI pentru actualizarea aplicatiilor la distanta.
- meniu interactiv
- thread de fundal care face polling pentru update-uri
- la update: incearca suprascrierea; daca fisierul e blocat (in rulare),
  salveaza in pending_updates/ si reincearca la fiecare 5 secunde.
- starea "rulanta" persista in .client_state_<id>.json intre reconectari.
"""

import socket
import threading
import json
import os
import base64
import hashlib
import time
import uuid
import sys

SERVER_HOST = os.environ.get("SERVER_HOST", "127.0.0.1")
SERVER_PORT = int(os.environ.get("SERVER_PORT", 5000))
DOWNLOAD_DIR = "downloaded_apps"
PENDING_DIR = "pending_updates"
POLL_INTERVAL = 10
RETRY_INTERVAL = 5
BUFFER_SIZE = 8192


class Client:
    def __init__(self, client_id=None):
        self.client_id = client_id or f"client-{uuid.uuid4().hex[:8]}"
        self.sock = None
        self.lock = threading.Lock()
        self.connected = False
        self.running_apps = set()
        self._open_handles = {}
        self.poll_thread = None
        self.retry_thread = None
        self.stop_event = threading.Event()
        os.makedirs(DOWNLOAD_DIR, exist_ok=True)
        os.makedirs(PENDING_DIR, exist_ok=True)
        self._restore_running_state()

    def log(self, msg):
        print(f"[CLIENT {self.client_id}] {msg}", flush=True)

    def _state_file_path(self):
        return f".client_state_{self.client_id}.json"

    def _save_running_state(self):
        try:
            with open(self._state_file_path(), "w") as f:
                json.dump({"running_apps": list(self.running_apps)}, f)
        except Exception as e:
            self.log(f"Eroare salvare stare: {e}")

    def _restore_running_state(self):
        path = self._state_file_path()
        if not os.path.exists(path):
            return
        try:
            with open(path, "r") as f:
                state = json.load(f)
            for app_name in state.get("running_apps", []):
                app_path = os.path.join(DOWNLOAD_DIR, app_name)
                if not os.path.exists(app_path):
                    continue
                try:
                    fh = open(app_path, "rb+")
                    self._open_handles[app_name] = fh
                    self.running_apps.add(app_name)
                    self.log(f"Stare restaurata: {app_name} RULANTA")
                except Exception as e:
                    self.running_apps.add(app_name)
                    self.log(f"Stare restaurata: {app_name} RULANTA (handle indisponibil: {e})")
        except Exception as e:
            self.log(f"Eroare restaurare stare: {e}")

    def _send(self, obj):
        obj["client_id"] = self.client_id
        data = (json.dumps(obj) + "\n").encode("utf-8")
        self.sock.sendall(data)

    def _recv(self):
        buf = b""
        while True:
            chunk = self.sock.recv(BUFFER_SIZE)
            if not chunk:
                raise ConnectionError("Server inchis")
            buf += chunk
            if b"\n" in buf:
                line, _, _ = buf.partition(b"\n")
                return json.loads(line.decode("utf-8"))

    def request(self, obj):
        with self.lock:
            self._send(obj)
            return self._recv()

    def connect(self, host=SERVER_HOST, port=SERVER_PORT):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((host, port))
            self.connected = True
            self.log(f"Conectat la {host}:{port} ca {self.client_id}")
            self.check_updates(verbose=True)
            self._start_background()
            return True
        except Exception as e:
            self.log(f"Eroare conectare: {e}")
            self.connected = False
            return False

    def disconnect(self):
        self.stop_event.set()
        self.connected = False
        for name, fh in list(self._open_handles.items()):
            try:
                fh.close()
            except Exception:
                pass
        self._open_handles.clear()
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self.log("Deconectat")

    def list_apps(self):
        resp = self.request({"command": "list_apps"})
        if resp.get("status") == "ok":
            return resp["apps"]
        self.log(f"Eroare: {resp.get('message')}")
        return []

    def download_app(self, name):
        resp = self.request({"command": "download_app", "name": name})
        if resp.get("status") != "ok":
            self.log(f"Eroare: {resp.get('message')}")
            return False
        raw = base64.b64decode(resp["data"])
        h = hashlib.sha256(raw).hexdigest()
        if h != resp["hash"]:
            self.log(f"Hash invalid pentru {name}")
            return False
        return self._apply_binary(name, raw, resp["version"])

    def check_updates(self, verbose=False):
        try:
            resp = self.request({"command": "check_updates"})
        except Exception as e:
            self.log(f"Poll esuat: {e}")
            return []
        updates = resp.get("updates", [])
        if updates:
            self.log(f"{len(updates)} update(uri) disponibile: " +
                     ", ".join(f"{u['name']} v{u['version']}" for u in updates))
            for u in updates:
                self.download_app(u["name"])
        elif verbose:
            self.log("Nu sunt update-uri")
        return updates

    def _apply_binary(self, name, raw, version):
        target = os.path.join(DOWNLOAD_DIR, name)
        try:
            self._write_exclusive(target, raw)
            self.log(f"{name} v{version} salvat in {target}")
            return True
        except (PermissionError, OSError) as e:
            pending = os.path.join(PENDING_DIR, name)
            with open(pending, "wb") as f:
                f.write(raw)
            self.log(f"{name} este blocat ({e.__class__.__name__}); "
                     f"pus in pending_updates/, retry la fiecare {RETRY_INTERVAL}s")
            return False

    def _write_exclusive(self, path, raw):
        """Optiunea (c) din clarificari: incearca deschiderea pentru scriere in mod
        exclusiv. Daca fisierul e tinut deschis de alt proces, OS-ul ridica eroare."""
        name = os.path.basename(path)
        if name in self.running_apps:
            raise PermissionError(f"App '{name}' marcata ca rulanta")
        with open(path, "wb") as f:
            f.write(raw)

    def _start_background(self):
        self.stop_event.clear()
        self.poll_thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.retry_thread = threading.Thread(target=self._retry_loop, daemon=True)
        self.poll_thread.start()
        self.retry_thread.start()

    def _poll_loop(self):
        while not self.stop_event.is_set() and self.connected:
            time.sleep(POLL_INTERVAL)
            if self.stop_event.is_set():
                break
            try:
                self.check_updates()
            except Exception as e:
                self.log(f"Poll esuat: {e}")
                self._try_reconnect()

    def _retry_loop(self):
        while not self.stop_event.is_set():
            time.sleep(RETRY_INTERVAL)
            if not os.path.isdir(PENDING_DIR):
                continue
            for fname in list(os.listdir(PENDING_DIR)):
                src = os.path.join(PENDING_DIR, fname)
                dst = os.path.join(DOWNLOAD_DIR, fname)
                try:
                    with open(src, "rb") as f:
                        raw = f.read()
                    if fname in self.running_apps:
                        continue
                    with open(dst, "wb") as f:
                        f.write(raw)
                    os.remove(src)
                    self.log(f"Retry reusit: {fname} suprascris")
                except (PermissionError, OSError):
                    pass

    def _try_reconnect(self):
        self.log("Incerc reconectarea...")
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.connect((SERVER_HOST, SERVER_PORT))
            self.connected = True
            self.log("Reconectat - verific update-uri pierdute")
            self.check_updates(verbose=True)
        except Exception as e:
            self.log(f"Reconectare esuata: {e}")
            self.connected = False

    def mark_running(self, name):
        """Tine un file handle deschis pentru scriere -> simuleaza un .exe in rulare."""
        path = os.path.join(DOWNLOAD_DIR, name)
        if not os.path.exists(path):
            self.log(f"{name} nu este descarcat")
            return
        if name in self.running_apps:
            self.log(f"{name} este deja marcata ca rulanta")
            return
        try:
            fh = open(path, "rb+")
            self._open_handles[name] = fh
            self.running_apps.add(name)
            self.log(f"{name} marcata ca RULANTA (fisier blocat)")
            self._save_running_state()
        except Exception as e:
            self.log(f"Nu pot bloca {name}: {e}")

    def mark_stopped(self, name):
        if name not in self.running_apps:
            self.log(f"{name} nu era marcata ca rulanta")
            return
        fh = self._open_handles.pop(name, None)
        if fh:
            try:
                fh.close()
            except Exception:
                pass
        self.running_apps.discard(name)
        self.log(f"{name} marcata ca OPRITA")
        self._save_running_state()

    def local_versions(self):
        out = {}
        if not os.path.isdir(DOWNLOAD_DIR):
            return out
        for fname in os.listdir(DOWNLOAD_DIR):
            fpath = os.path.join(DOWNLOAD_DIR, fname)
            try:
                with open(fpath, "rb") as f:
                    out[fname] = hashlib.sha256(f.read()).hexdigest()[:12]
            except Exception:
                pass
        return out


MENU = """
====== Activitate 20 - Client ======
 1. Listeaza aplicatiile de pe server
 2. Descarca o aplicatie
 3. Verifica update-uri (manual)
 4. Aplicatii descarcate local
 5. Marcheaza aplicatie ca RULANTA (blocheaza fisierul)
 6. Marcheaza aplicatie ca OPRITA
 7. Reconecteaza
 0. Iesire
====================================
"""


def main():
    cid = sys.argv[1] if len(sys.argv) > 1 else None
    client = Client(client_id=cid)
    if not client.connect():
        return

    while True:
        print(MENU)
        choice = input("Optiune: ").strip()
        if choice == "1":
            apps = client.list_apps()
            for a in apps:
                print(f"  - {a['name']:<20} v{a['version']:<3} {a['size']} bytes  {a['hash'][:12]}")
        elif choice == "2":
            name = input("Nume aplicatie: ").strip()
            client.download_app(name)
        elif choice == "3":
            client.check_updates(verbose=True)
        elif choice == "4":
            for n, h in client.local_versions().items():
                tag = "[RUL]" if n in client.running_apps else "     "
                print(f"  {tag} {n}  hash={h}")
        elif choice == "5":
            client.mark_running(input("Nume aplicatie: ").strip())
        elif choice == "6":
            client.mark_stopped(input("Nume aplicatie: ").strip())
        elif choice == "7":
            client._try_reconnect()
        elif choice == "0":
            client.disconnect()
            break
        else:
            print("Optiune invalida")


if __name__ == "__main__":
    main()