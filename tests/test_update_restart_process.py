"""Actual window close, process handoff and event-loop exit in a disposable profile.
The candidate lookup is substituted; cryptographic checks have separate tests.
"""
import os, subprocess, time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import QTimer, QSettings
from PySide6.QtWidgets import QApplication
import pdf_werkbank as m

app=QApplication.instance() or QApplication([])
with TemporaryDirectory() as tmp:
 root=Path(tmp);candidate=root/'PDF-Werkbank-9.0.0.exe';proof=root/'started.txt'
 src=root/'Probe.cs'
 src.write_text('using System; using System.IO; class Probe { static void Main() { File.WriteAllText(Environment.GetEnvironmentVariable("PDF_UPDATE_TEST_PROOF"),"started"); } }')
 csc=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
 subprocess.run([str(csc),'/nologo','/target:winexe','/out:'+str(candidate),str(src)],check=True,capture_output=True)
 launched=[];real_popen=subprocess.Popen
 def launch(*args,**kwargs):
  process=real_popen(*args,**kwargs);launched.append(process);return process
 with patch.dict(os.environ,PDF_UPDATE_TEST_PROOF=str(proof)),patch.object(m,'prepared_update',return_value=candidate),patch.object(m.subprocess,'Popen',side_effect=launch):
  w=m.Window();w.favorite_settings.setValue('test/preserve','unchanged');w.show()
  QTimer.singleShot(100,w.restart_for_update)
  QTimer.singleShot(10000,app.quit)
  app.exec()
  assert not w.isVisible() and w._update_restarting
  deadline=time.monotonic()+5
  while not proof.exists() and time.monotonic()<deadline:time.sleep(.05)
  assert proof.read_text()=='started'
  assert len(launched)==1 and launched[0].wait(timeout=5)==0
  assert w.favorite_settings.value('test/preserve')=='unchanged'
print('PASS: real controlled process launch, old window closed, event loop ended, settings retained; isolated neutral candidate')
