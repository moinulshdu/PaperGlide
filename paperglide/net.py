"""Downloads through Qt, which uses the certificates and proxy of the computer. Works in any thread."""
import hashlib
import os

from PySide6.QtCore import QEventLoop, QTimer, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest

from . import __version__


def _request(url):
    r = QNetworkRequest(QUrl(url))
    r.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy)
    r.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "PaperGlide/" + __version__)
    return r


def text(parent, url, done, timeout=15000):
    """done(text, error) in the window's thread."""
    net = QNetworkAccessManager(parent)
    r = _request(url)
    r.setTransferTimeout(timeout)
    rep = net.get(r)

    def fin():
        code = rep.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        ok = rep.error() == QNetworkReply.NetworkError.NoError
        body = bytes(rep.readAll()).decode("utf-8", "replace")
        rep.deleteLater()
        net.deleteLater()
        done(body if ok else "", "" if ok else "404" if code == 404 else rep.errorString() or "no connection")
    rep.finished.connect(fin)


def ask(parent, q, done, timeout=30000):
    """Sends a request of sync.Sync; done(dict(status, body, date, location)) in the window's thread. status 0: no connection.

    raw: the answer is a file (bytes). body may be bytes too."""
    raw = bool(q.get("raw"))
    if raw or isinstance(q["body"], bytes):
        timeout = max(timeout, 90000)                          # without any progress
    net = QNetworkAccessManager(parent)
    r = _request(q["url"])
    r.setTransferTimeout(timeout)
    r.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute, QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)      # the key goes to Google only
    for k, v in q["headers"].items():
        r.setRawHeader(k.encode(), v.encode())
    rep = net.sendCustomRequest(r, q["method"].encode(), q["body"] if isinstance(q["body"], bytes) else (q["body"] or "").encode("utf-8"))

    def fin():
        code = rep.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        b = bytes(rep.readAll())
        ok = rep.error() == QNetworkReply.NetworkError.NoError
        a = dict(status=int(code or 0) if ok or int(code or 0) >= 300 else 0, body=b if raw and code == 200 else b.decode("utf-8", "replace"), date=bytes(rep.rawHeader("Date")).decode("latin-1"),
                 location=bytes(rep.rawHeader("Location")).decode("latin-1"))
        rep.deleteLater()
        net.deleteLater()
        done(a)
    rep.finished.connect(fin)
    return rep


def download(url, path, size=0, sha256="", progress=None, stop=lambda: False):
    """Saves url as path; raises OSError when it is not complete or not the expected file."""
    loop = QEventLoop()
    net = QNetworkAccessManager()
    r = _request(url)
    r.setTransferTimeout(60000)
    rep = net.get(r)
    h, n, tmp = hashlib.sha256(), 0, path + ".part"
    with open(tmp, "wb") as fh:
        def got():
            nonlocal n
            b = bytes(rep.readAll())
            fh.write(b)
            h.update(b)
            n += len(b)
            if progress:
                progress(n, size or int(rep.header(QNetworkRequest.KnownHeaders.ContentLengthHeader) or 0))
        rep.readyRead.connect(got)
        rep.finished.connect(loop.quit)
        t = QTimer()
        t.timeout.connect(lambda: rep.abort() if stop() else None)
        t.start(200)
        if not rep.isFinished():
            loop.exec()
        got()
        t.stop()
    err = "" if rep.error() == QNetworkReply.NetworkError.NoError else rep.errorString()
    rep.deleteLater()
    if not err and size and n != size:
        err = "the download was not complete"
    if not err and sha256 and h.hexdigest() != sha256.lower():
        err = "the file is not the published one, so it was thrown away"
    if err:
        os.unlink(tmp)
        raise OSError(err)
    os.replace(tmp, path)
    return path
