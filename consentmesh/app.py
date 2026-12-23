"""Local review screen. Run: python app.py, then open http://127.0.0.1:8000"""
import html, json, secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs
from consentmesh import Mesh, Denied, redact

TOKEN = secrets.token_hex(16)
e = lambda s: html.escape(str(s))

def button(action, label, **fields):
    hidden = "".join(f'<input type="hidden" name="{k}" value="{e(v)}">'
                     for k, v in dict(fields, token=TOKEN, action=action).items())
    return f'<form method="post" style="display:inline">{hidden}<button>{label}</button></form> '

def page(m):
    out = ['<!doctype html><meta charset="utf-8"><title>ConsentMesh review</title>'
           '<style>:root{color-scheme:light dark}body{font:16px system-ui;max-width:44rem;margin:2rem auto;padding:0 1rem}'
           'article{border:1px solid #888;border-radius:8px;padding:1rem;margin:1rem 0}</style>'
           '<h1>Review suggestions</h1><p>Synthetic data only. Ledger: ',
           "intact" if m.verify() else "<b>ALTERED</b>", '. <a href="/export">Export accepted</a></p>']
    rows = m.db.execute("select id,record,text,agent,status,owner from claim where status!='withdrawn'").fetchall()
    for cid, rid, text, agent, status, owner in rows:
        try:
            source = redact(m.read(rid, "analyst", "research"))
        except Denied:
            continue
        out.append(f"<article><b>{e(text)}</b><p>Source {e(rid)}: {e(source)}</p>"
                   f"<p>Suggested by {e(agent)} agent. Status: {e(status)} {e(owner or '')}</p>")
        if status == "proposed":
            out.append(button("accept", "Accept", claim=cid) + button("reject", "Reject", claim=cid))
        out.append(button("revoke", "Withdraw consent for this source", record=rid) + "</article>")
    return "".join(out)

def handler(m, user="reviewer-1"):
    class H(BaseHTTPRequestHandler):
        def send(self, code, body, kind="text/html"):
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode())

        def local(self):
            return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

        def do_GET(self):
            if not self.local(): return self.send(403, "Forbidden")
            if self.path == "/export":
                return self.send(200, json.dumps(m.export(), indent=1), "application/json")
            self.send(200, page(m))

        def do_POST(self):
            form = {k: v[0] for k, v in parse_qs(
                self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()).items()}
            if not self.local() or form.get("token") != TOKEN: return self.send(403, "Forbidden")
            try:
                if form["action"] == "revoke": m.revoke(form["record"])
                else: m.decide(int(form["claim"]), user, form["action"] == "accept")
            except (Denied, KeyError, ValueError):
                return self.send(400, "Request refused")
            self.send_response(303)
            self.send_header("Location", "/")
            self.end_headers()
        def log_message(self, *a): pass
    return H

def demo():
    m = Mesh()
    for i, text in enumerate(["The clinic is two buses away. The fee is more than we can manage.",
                              "The staff do not listen to us."], 1):
        m.ingest(f"r{i}", f"p{i}", text, ["research"], ["analyst"])
        m.propose(f"r{i}", "analyst", "research")
    return m

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8000), handler(demo())).serve_forever()
