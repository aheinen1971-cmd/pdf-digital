"""Loopback-only test with a dummy model. Covers auth, framing, FIFO and data separation."""
import http.client
import json
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import QCoreApplication, QObject, Signal, QTimer
from shared_ai import Service

app = QCoreApplication.instance() or QCoreApplication([])


class Fake(QObject):
    finished = Signal(str, bool)
    failed = Signal(str)
    status = Signal(str)
    active = False

    def stop(self):
        self.active = False

    def start_payload(self, body):
        assert not self.active
        self.active = True
        self.payload = body
        QTimer.singleShot(20, self.complete)

    def complete(self):
        self.active = False
        self.finished.emit(self.payload["messages"][1]["content"], False)


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    broker = Service(app, Fake())
    assert broker.listen(folder)
    meta = json.loads(broker.file.read_text())
    seen = []

    def request(text, origin="null", authorized=True, path="/assist"):
        con = http.client.HTTPConnection("127.0.0.1", meta["port"], timeout=4)
        headers = {"Content-Type":"application/json", "Origin":origin}
        if authorized:
            headers["Authorization"] = "Bearer " + meta["token"]
        data = dict(lang="de", text=text, task="summary", question="")
        try:
            con.request("POST", path, json.dumps(data), headers)
            reply = con.getresponse()
            seen.append((reply.status, json.loads(reply.read()).get("text")))
        finally:
            con.close()

    def run():
        request("bad", authorized=False)
        request("origin", origin="https://example.invalid")
        request("unknown", path="/other")
        request("x"*4001)
        request("März")
        request("עברית")

    thread = threading.Thread(target=run)
    thread.start()
    limit = time.monotonic() + 10
    while thread.is_alive():
        app.processEvents()
        assert time.monotonic() < limit
        time.sleep(.002)
    broker.close()
    assert seen == [(403,None)]*3 + [(400,None),(200,"März"),(200,"עברית")], seen
    assert not list(folder.iterdir())
print("PASS loopback authorization, origin, endpoint, size, Unicode and cleanup")
