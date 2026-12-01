"""Control remoto desde el teléfono: pequeño servidor web en la red local."""
from __future__ import annotations

import html
import json
import secrets
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from string import Template
from urllib.parse import parse_qs, urlparse

from PySide6.QtCore import QObject, Signal

from .i18n import tr

COMMANDS = {"toggle", "next", "prev", "faster", "slower", "fwd", "back", "restart", "section"}

_REMOTE_TEMPLATE = Template("""<!doctype html><html lang="$lang"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>$title</title><style>
body{margin:0;font:17px system-ui,sans-serif;background:#111;color:#eee;padding:18px}
h1{font-size:20px;margin:0 0 14px}.row{display:flex;gap:10px;margin-bottom:10px}
button{flex:1;min-height:64px;font-size:20px;border:0;border-radius:14px;background:#2a2a2a;color:#eee}
button.main{background:#ff7a59;color:#111;font-weight:700}
#secs button{display:block;width:100%;min-height:52px;margin-bottom:8px;text-align:left;padding:0 16px;font-size:17px}
#st{color:#999;margin:8px 0 16px;font-size:15px}</style></head><body>
<h1>$heading</h1>
<div class="row"><button class="main" onclick="c('toggle')">$toggle</button></div>
<div class="row"><button onclick="c('prev')">$prev</button><button onclick="c('next')">$next</button></div>
<div class="row"><button onclick="c('slower')">$slower</button><button onclick="c('faster')">$faster</button></div>
<div class="row"><button onclick="c('back')">$back</button><button onclick="c('fwd')">$fwd</button></div>
<div class="row"><button onclick="c('restart')">$restart</button></div>
<div id="st"></div><div id="secs"></div>
<script>
const T=encodeURIComponent(new URLSearchParams(location.search).get('t')||'');
async function c(cmd,i){try{await fetch('/api/cmd?t='+T+'&c='+cmd+(i!=null?'&i='+i:''),{method:'POST'})}catch(e){}load()}
async function load(){try{const r=await fetch('/api/state?t='+T);if(!r.ok)throw 0;const s=await r.json();
document.getElementById('st').textContent=(s.open?(s.paused?$st_paused:$st_running):$st_closed)+$st_speed+s.speed;
const d=document.getElementById('secs');d.innerHTML='';
s.sections.forEach((n,i)=>{const b=document.createElement('button');b.textContent=(i+1)+'. '+n;b.onclick=()=>c('section',i);d.appendChild(b)})}catch(e){document.getElementById('st').textContent=$st_disconnected}}
load();setInterval(load,2000);
</script></body></html>""")


def remote_page(lang: str = "es") -> str:
    return _REMOTE_TEMPLATE.substitute(
        lang="en" if lang == "en" else "es",
        title=html.escape(tr(lang, "remote.title")),
        heading=html.escape(tr(lang, "remote.heading")),
        toggle=html.escape(tr(lang, "remote.toggle")),
        prev=html.escape(tr(lang, "remote.prev")),
        next=html.escape(tr(lang, "remote.next")),
        slower=html.escape(tr(lang, "remote.slower")),
        faster=html.escape(tr(lang, "remote.faster")),
        back=html.escape(tr(lang, "remote.back")),
        fwd=html.escape(tr(lang, "remote.fwd")),
        restart=html.escape(tr(lang, "remote.restart")),
        st_paused=json.dumps(tr(lang, "remote.st_paused")),
        st_running=json.dumps(tr(lang, "remote.st_running")),
        st_closed=json.dumps(tr(lang, "remote.st_closed")),
        st_speed=json.dumps(tr(lang, "remote.st_speed")),
        st_disconnected=json.dumps(tr(lang, "remote.st_disconnected")),
    )


REMOTE_PAGE = remote_page("es")


def local_ip() -> str:
    """IP de la interfaz con ruta por defecto (no envía paquetes)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return "127.0.0.1"


class RemoteBridge(QObject):
    """Servidor HTTP en un hilo; los comandos llegan a Qt mediante una señal."""

    command = Signal(str, int)

    def __init__(self):
        super().__init__()
        self.state = {"open": False, "paused": True, "speed": 0, "sections": []}
        self.token = ""
        self.lang = "es"
        self.server: ThreadingHTTPServer | None = None
        self.port = 0
        self.error = ""

    def start(self, port: int, token: str, host: str = "0.0.0.0", lang: str | None = None) -> str:
        """Inicia el servidor. Devuelve la URL para el teléfono, o "" si falla (ver self.error)."""
        self.stop()
        self.token = token
        if lang is not None:
            self.lang = lang
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code: int, body: bytes = b"", ctype: str = "text/plain"):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if body:
                    self.wfile.write(body)

            def _auth(self, q) -> bool:
                given = q.get("t", [""])[0]
                if not bridge.token or not secrets.compare_digest(given.encode(), bridge.token.encode()):
                    self._send(403, b"forbidden")
                    return False
                return True

            def do_GET(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if not self._auth(q):
                    return
                if u.path == "/":
                    self._send(200, remote_page(bridge.lang).encode(), "text/html; charset=utf-8")
                elif u.path == "/api/state":
                    self._send(200, json.dumps(bridge.state).encode(), "application/json")
                else:
                    self._send(404, b"not found")

            def do_POST(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if not self._auth(q):
                    return
                if u.path != "/api/cmd":
                    self._send(404, b"not found")
                    return
                cmd = q.get("c", [""])[0]
                if cmd not in COMMANDS:
                    self._send(400, b"bad command")
                    return
                try:
                    idx = int(q.get("i", ["-1"])[0])
                except ValueError:
                    idx = -1
                bridge.command.emit(cmd, idx)
                self._send(200, b"{}", "application/json")

        try:
            self.server = ThreadingHTTPServer((host, port), Handler)
        except OSError as e:
            self.server = None
            self.error = tr(self.lang, "remote.port_error", port=port, err=e)
            return ""
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return f"http://{local_ip()}:{self.port}/?t={token}"

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
        self.port = 0
        self.error = ""
