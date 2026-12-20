"""Simulate model delivery on loopback. Never contact an external host."""
import hashlib
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication, QTimer
import local_ai as ai

app=QCoreApplication([])
payload=b"offline test"*64000
class Host(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length",str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload[:16000])
            time.sleep(.15)
            self.wfile.write(payload[16000:])
        except OSError:
            pass

with ThreadingHTTPServer(("127.0.0.1",0),Host) as server, TemporaryDirectory() as tmp:
    Thread(target=server.serve_forever,daemon=True).start()
    url=f"http://127.0.0.1:{server.server_port}/?download=true"
    for name in (ai.LARGE_NAME,ai.MODEL_NAME):
        target=Path(tmp)/name
        for mode in ("invalid","cancel","valid"):
            target.write_bytes(b"previous")
            state=[]
            digest=hashlib.sha256(payload).hexdigest() if mode!="invalid" else "0"*64
            with patch.object(ai,"model_spec",return_value=(len(payload),digest,url)):
                job=ai.ModelDownload(target,app)
                job.failed.connect(lambda _:state.append(False))
                job.finished.connect(lambda:state.append(True))
                if mode=="cancel":
                    job.progress.connect(lambda _: QTimer.singleShot(0,job.stop))
                job.start()
                limit=time.monotonic()+10
                while job.reply is not None:
                    app.processEvents()
                    time.sleep(.005)
                    assert time.monotonic()<limit
                assert state==([] if mode=="cancel" else [mode=="valid"]),state
                assert target.read_bytes()==(payload if mode=="valid" else b"previous")
                print(name,mode,"PASS")
    server.shutdown()
