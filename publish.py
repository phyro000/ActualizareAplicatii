"""
Script admin pentru publicarea unei versiuni noi de aplicatie.
Optiuni:
  - publica un fisier local pe server prin protocolul JSON  (publish_version)
  - sau, daca rulezi pe aceeasi masina ca serverul, suprascrie direct in apps/

Utilizare:
  python publish.py <nume_aplicatie> <cale_fisier_nou> [--remote host:port]
"""

import sys
import os
import socket
import json
import base64
import shutil

SERVER_HOST = os.environ.get("SERVER_HOST", "127.0.0.1")
SERVER_PORT = int(os.environ.get("SERVER_PORT", 5000))


def publish_remote(app_name, file_path, host, port):
    with open(file_path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode("ascii")
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.connect((host, port))
    msg = {
        "command": "publish_version",
        "client_id": "admin",
        "name": app_name,
        "data": b64,
    }
    s.sendall((json.dumps(msg) + "\n").encode("utf-8"))
    buf = b""
    while b"\n" not in buf:
        buf += s.recv(8192)
    resp = json.loads(buf.split(b"\n", 1)[0].decode("utf-8"))
    s.close()
    print(f"[PUBLISH] {resp}")


def publish_local(app_name, file_path):
    os.makedirs("apps", exist_ok=True)
    shutil.copyfile(file_path, os.path.join("apps", app_name))
    print(f"[PUBLISH] {app_name} suprascris in apps/. "
          f"Serverul va detecta noul hash la urmatorul scan_apps() (la primul check_updates).")


def main():
    if len(sys.argv) < 3:
        print("Usage: python publish.py <app_name> <new_file_path> [--remote host:port]")
        sys.exit(1)

    app_name, file_path = sys.argv[1], sys.argv[2]
    if not os.path.isfile(file_path):
        print(f"Fisierul {file_path} nu exista")
        sys.exit(1)

    if "--remote" in sys.argv:
        idx = sys.argv.index("--remote")
        host, port = sys.argv[idx + 1].split(":")
        publish_remote(app_name, file_path, host, int(port))
    else:
        publish_local(app_name, file_path)


if __name__ == "__main__":
    main()
