"""Offline queue, isolation, overload and cancellation. No real documents or model needed."""
from tempfile import TemporaryDirectory
from pathlib import Path
from PySide6.QtCore import QCoreApplication, QObject, Signal
from local_ai import LocalTextEngine
from shared_ai import Service, payload, LANGS, LANGUAGES

app = QCoreApplication.instance() or QCoreApplication([])


class Runner(QObject):
    finished = Signal(str, bool)
    failed = Signal(str)
    status = Signal(str)
    active = False

    def start_payload(self, body):
        assert not self.active
        self.active = True
        self.payload = body

    def stop(self):
        self.active = False

    def complete(self):
        self.active = False
        self.finished.emit(self.payload, False)
        app.processEvents()


with TemporaryDirectory() as tmp:
    folder = Path(tmp)
    q = Service(app, Runner())
    assert q.listen(folder)
    assert not Service(app, Runner()).listen(folder)
    jobs = [LocalTextEngine(folder/"engine", folder/"model", app) for _ in range(10)]
    seen = []
    for i, client in enumerate(jobs):
        client.queue = q
        client.finished.connect(lambda text, _, i=i: seen.append((i, text)))
        assert q.submit(client, str(i)) == (i < 9)
    jobs[0].stop()
    jobs[4].stop()
    while q.runner.active:
        q.runner.complete()
    assert seen == [(i, str(i)) for i in range(1,9) if i != 4], seen
    assert q.idle.isActive()
    q.close()
    assert not q.file.exists()
    assert not q.submit(jobs[0], "late")
    assert len(LANGS) == 20
    for lang in LANGS:
        for task in ("ask", "summary", "explain"):
            body = payload(dict(lang=lang, task=task, text="ID: 7384", question="ID?" if task == "ask" else ""))
            assert LANGUAGES[lang] in body["messages"][0]["content"]
            assert "7384" in body["messages"][1]["content"]
            if task != "ask":
                assert body["messages"][1]["content"] == "ID: 7384"
    for change in (dict(text=""),dict(text="a"*4001),dict(question="a"*401),dict(lang="xx"),
                   dict(task="execute"),dict(question=""),dict(question=None)):
        try:
            payload(dict(lang="de", task="ask", text="Hello", question="ID?") | change)
        except ValueError:
            continue
        raise AssertionError(change)
print("PASS FIFO, cancellation, overload, isolation, lock, shutdown, 20 languages x 3 modes")
