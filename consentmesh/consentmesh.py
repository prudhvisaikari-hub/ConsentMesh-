"""ConsentMesh core: consent checks, hash-chained ledger, human review, revocation."""
import hashlib, json, re, secrets, sqlite3, time

# Each agent sees only the fields listed here
ALLOW = {"coding": {"text"}, "synthesis": {"claim"}}
THEMES = {"access": ["clinic", "bus", "distance"], "cost": ["fee", "money", "afford"],
          "trust": ["trust", "listen", "rude"]}
PII = [r"[\w.+-]+@[\w-]+\.[\w.]+", r"(?:\+91[\s-]?)?\b[6-9]\d{4}[\s-]?\d{5}\b"]

class Denied(Exception): pass

def redact(s):
    for p in PII: s = re.sub(p, "[REDACTED]", s)
    return s

class Mesh:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)  # one request at a time
        self.db.executescript("""
        create table if not exists record(id text primary key, subject text, body text,
          purposes text, roles text, expires real, revoked int default 0, salt text);
        create table if not exists claim(id integer primary key, record text, text text,
          agent text, status text default 'proposed', owner text);
        create table if not exists ledger(seq integer primary key, entry text, hash text);""")

    def log(self, actor, action, obj, **extra):
        last = self.db.execute("select hash from ledger order by seq desc limit 1").fetchone()
        entry = json.dumps(dict(at=time.time(), actor=actor, action=action, obj=obj,
                                prev=last[0] if last else "", **extra), sort_keys=True)
        self.db.execute("insert into ledger(entry,hash) values(?,?)",
                        (entry, hashlib.sha256(entry.encode()).hexdigest()))
        self.db.commit()

    def verify(self):
        prev = ""
        for entry, h in self.db.execute("select entry,hash from ledger order by seq"):
            if hashlib.sha256(entry.encode()).hexdigest() != h or json.loads(entry)["prev"] != prev:
                return False
            prev = h
        return True

    def ingest(self, rid, subject, body, purposes, roles, days=365):
        salt = secrets.token_hex(16)
        self.db.execute("insert into record values(?,?,?,?,?,?,0,?)", (rid, subject, body,
            json.dumps(purposes), json.dumps(roles), time.time() + days * 86400, salt))
        self.log("intake", "ingest", rid, digest=hashlib.sha256((salt + body).encode()).hexdigest())

    def read(self, rid, role, purpose, agent=None):
        r = self.db.execute("select body,purposes,roles,expires,revoked from record where id=?",
                            (rid,)).fetchone()
        ok = (r is not None and not r[4] and time.time() < r[3]
              and purpose in json.loads(r[1]) and role in json.loads(r[2])
              and (agent is None or "text" in ALLOW.get(agent, ())))
        self.log(agent or role, "read" if ok else "denied", rid, purpose=purpose)
        if not ok: raise Denied(rid)
        return r[0]

    def propose(self, rid, role, purpose):
        """Keyword stand-in for a local model. Replace the matching, keep the checks."""
        body = self.read(rid, role, purpose, agent="coding")
        ids = []
        for sentence in re.split(r"(?<=[.!?])\s+", body):
            for theme, words in THEMES.items():
                if any(re.search(rf"\b{w}", sentence, re.I) for w in words):
                    cur = self.db.execute("insert into claim(record,text,agent) values(?,?,?)",
                        (rid, f"{theme}: {redact(sentence)}", "coding"))
                    ids.append(cur.lastrowid)
                    self.log("coding", "propose", rid, claim=cur.lastrowid)
        return ids

    def decide(self, claim, user, accept):
        status = "accepted" if accept else "rejected"
        cur = self.db.execute("update claim set status=?, owner=? where id=? and status='proposed'",
                              (status, user, claim))
        if not cur.rowcount: raise Denied("claim is not open for review")
        self.log(user, status, str(claim))

    def revoke(self, rid):
        self.db.execute("update record set revoked=1, body=null, salt=null where id=?", (rid,))
        self.db.execute("update claim set status='withdrawn', text=null where record=?", (rid,))
        self.log("admin", "revoke", rid)

    def export(self):
        rows = self.db.execute("select id,text,agent,owner,record from claim where status='accepted' "
            "and record in (select id from record where revoked=0 and expires>?)", (time.time(),))
        return [dict(zip(("claim", "text", "agent", "accountable", "source"), r)) for r in rows]
