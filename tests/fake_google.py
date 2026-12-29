"""A stand-in for Google's sign-in and Google Drive, so that sync can be tested without the internet."""
import email.utils
import hashlib
import json
import re
import threading
import time
from urllib.parse import parse_qs, urlsplit

CLIENT = "123456789012-abcdefabcdef.apps.googleusercontent.com"
SETUP = json.dumps({"installed": {"client_id": CLIENT, "client_secret": "GOCSPX-test"}})


class Google:
    def __init__(self):
        self.files, self.n, self.log = {}, 0, []
        self.refresh, self.access, self.codes = set(), {}, {}
        self.offline = self.full = self.broken = self.revoked = False
        self.allow = True                    # the user has already said yes
        self.skew = 0
        self.mail = "old@example.com"
        self.puts = {}                       # uploads of sound files that were announced
        self.late = set()                    # files that the list does not show yet
        self.lock = threading.Lock()

    def handle(self, q):
        """The answer to a request of sync.Sync."""
        with self.lock:
            if self.offline:
                return dict(status=0, body="", date="")
            code, body = self._do(q)
            self.log.append((q["headers"].get("X-HTTP-Method-Override") or q["method"], urlsplit(q["url"]).path, code))
            loc, self.loc = self.loc, ""
            return dict(status=code, location=loc, body=body if isinstance(body, (str, bytes)) else json.dumps(body), date=email.utils.formatdate(time.time() + self.skew, usegmt=True))

    loc = ""

    @property
    def sounds(self):
        return {i: f for i, f in self.files.items() if isinstance(f["body"], bytes)}

    def about(self, i):
        f = self.files[i]
        r = dict(id=i, name=f["name"], createdTime=f["t"], mimeType="application/vnd.google-apps.folder" if f.get("folder") else "application/json", trashed=bool(f.get("trash") or self.files.get(f.get("parent"), {}).get("trash")))
        return r if f.get("folder") else dict(r, size=str(len(_raw(f["body"]))), md5Checksum=hashlib.md5(_raw(f["body"])).hexdigest())

    @property
    def devices(self):
        return {i: f for i, f in self.files.items() if not f.get("folder") and not isinstance(f["body"], bytes) and not self.about(i)["trashed"]}

    def token(self):
        self.n += 1
        t = "at%d" % self.n
        self.access[t] = time.time() + 3600
        return t

    def _do(self, q):
        u = urlsplit(q["url"])
        method = q["headers"].get("X-HTTP-Method-Override") or q["method"]
        if self.broken:
            return 503, "<html>busy</html>"
        if u.netloc == "oauth2.googleapis.com":
            f = {k: v[0] for k, v in parse_qs(q["body"]).items()}
            if u.path == "/revoke":
                self.refresh.clear()
                self.access.clear()
                return 200, {}
            if f.get("client_id") != CLIENT:
                return 401, dict(error="invalid_client")
            if u.path == "/device/code":
                if f["scope"] != "https://www.googleapis.com/auth/drive.file":        # as measured in December 2026, whatever the documentation says
                    return 400, dict(error="invalid_scope", error_description="Invalid device flow scope: " + f["scope"])
                self.n += 1
                self.codes["dc%d" % self.n] = 0
                return 200, dict(device_code="dc%d" % self.n, user_code="ABCD-EFGH", verification_url="https://www.google.com/device", expires_in=1800, interval=1)
            if f["grant_type"].endswith("device_code"):
                self.codes[f["device_code"]] += 1
                if not self.allow or self.codes[f["device_code"]] < 2:
                    return 428, dict(error="authorization_pending")
                self.n += 1
                rt = "rt%d" % self.n
                self.refresh.add(rt)
                return 200, dict(access_token=self.token(), refresh_token=rt, expires_in=3600, scope="https://www.googleapis.com/auth/drive.file")
            if f["refresh_token"] not in self.refresh:
                return 400, dict(error="invalid_grant")
            return 200, dict(access_token=self.token(), expires_in=3600)
        t = q["headers"].get("Authorization", "")[7:]
        if self.access.get(t, 0) < time.time():
            return 401, dict(error=dict(code=401, errors=[dict(reason="authError")]))
        m = re.search(r"/files/([\w-]+)", u.path)
        a = parse_qs(u.query)
        if u.path == "/drive/v3/about":
            return 200, dict(user=dict(emailAddress=self.mail))
        if u.path.startswith("/put/"):
            d = self.puts.pop(u.path[5:])
            assert method == "PUT" and isinstance(q["body"], bytes)
            if self.full:
                return 403, dict(error=dict(code=403, errors=[dict(reason="storageQuotaExceeded")]))
            self.n += 1
            i = "sound%05d" % self.n
            self.files[i] = dict(name=d["name"], body=q["body"], t="%012d" % self.n, parent=d["parents"][0])
            return 200, self.about(i)
        if a.get("uploadType") == ["resumable"]:
            d = json.loads(q["body"])
            assert self.files[d["parents"][0]]["folder"]
            self.n += 1
            self.puts["p%d" % self.n] = d
            self.loc = "https://www.googleapis.com/put/p%d" % self.n
            return 200, ""
        if method == "GET" and not m:
            assert a["q"] == ["trashed=false"]
            return 200, dict(files=[self.about(i) for i, f in self.files.items() if i not in self.late and not self.about(i)["trashed"]])
        if m and m.group(1) not in self.files:
            return 404, dict(error=dict(code=404, errors=[dict(reason="notFound")]))
        if method == "GET":
            return 200, self.files[m.group(1)]["body"] if a.get("alt") == ["media"] else self.about(m.group(1))
        if method == "DELETE":
            del self.files[m.group(1)]
            return 204, ""
        if self.full:
            return 403, dict(error=dict(code=403, errors=[dict(reason="storageQuotaExceeded")]))
        if method == "PATCH":
            i, b = m.group(1), q["body"]
            self.files[i]["body"] = b
        elif "uploadType" not in a:
            d = json.loads(q["body"])
            assert method == "POST" and d["mimeType"].endswith(".folder")
            self.n += 1
            self.files["fold%05d" % self.n] = dict(name=d["name"], body="", t="%012d" % self.n, folder=True)
            return 200, dict(id="fold%05d" % self.n)
        else:
            assert method == "POST" and a["uploadType"] == ["multipart"]
            parts = q["body"].split("--" + q["headers"]["Content-Type"].split("boundary=")[1])
            head, b = (p.split("\r\n\r\n", 1)[1][:-2] for p in parts[1:3])
            head = json.loads(head)
            assert self.files[head["parents"][0]]["folder"]
            self.n += 1
            i = "file%05d" % self.n
            self.files[i] = dict(name=head["name"], body=b, t="%012d" % self.n, parent=head["parents"][0])
        json.loads(b)
        return 200, dict(id=i, md5Checksum=hashlib.md5(b.encode()).hexdigest())


def _raw(b):
    return b if isinstance(b, bytes) else b.encode()
