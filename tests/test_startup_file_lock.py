"""Compile the real Windows launcher and reproduce a locked readiness marker.

Only temporary profiles/processes/files are used. No personal installation starts.
"""
import json, os, subprocess, tempfile
from pathlib import Path

repo = Path(__file__).resolve().parents[1]
csc = Path(os.environ['WINDIR']) / 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
harness = r'''
using System;
using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Threading;
class LockTest {
 public static int Main(string[] args) {
  if(args.Length > 0) {
   string marker = Environment.GetEnvironmentVariable("PDF_WERKBANK_STARTUP_READY");
   if(args[0] == "exit") return 17;
   if(args[0] == "backup") return 23;
   if(args[0] == "timeout") { Thread.Sleep(40000); return 0; }
   if(args[0] == "locked") {
    using(var file = new FileStream(marker,FileMode.Create,FileAccess.Write,FileShare.Read)) {
     file.WriteByte(1); file.Flush(); Thread.Sleep(1200);
    }
   } else File.WriteAllText(marker,"ready");
   return 0;
  }
  var method = typeof(Launcher).GetMethod("StartAndWait",BindingFlags.NonPublic|BindingFlags.Static);
  string expected = Environment.GetEnvironmentVariable("EXPECT_OLD");
  foreach(string mode in new[]{"locked","locked","locked","locked","locked","normal","exit","backup","timeout"}) {
   var run = new ProcessStartInfo(Assembly.GetExecutingAssembly().Location,mode) {UseShellExecute=false,CreateNoWindow=true};
   Exception failure=null;
   try { method.Invoke(null,new object[]{run}); }
   catch(TargetInvocationException ex) { failure=ex.InnerException; }
   bool ok = mode=="locked" ? (expected=="1" ? failure is IOException : failure==null)
    : mode=="normal" ? failure==null
    : mode=="timeout" ? failure is TimeoutException
    : mode=="backup" ? failure!=null && failure.GetType().Name=="UpdateBackupException"
    : failure is IOException;
   Console.WriteLine(mode+":"+(ok?"PASS":"FAIL")+(failure==null?"":" "+failure.GetType().Name+" "+failure.HResult));
   if(!ok) return 1;
   Thread.Sleep(1300);
  }
  return 0;
 }
}
'''
results = {}
with tempfile.TemporaryDirectory(prefix='pdf-lock-regression-') as tmp:
    root = Path(tmp)
    (root/'Harness.cs').write_text(harness, encoding='utf-8')
    old = subprocess.check_output(['git','show','HEAD:Launcher.cs'],cwd=repo)
    for label, source in [('before',old),('after',(repo/'Launcher.cs').read_bytes())]:
        (root/'Launcher.cs').write_bytes(source)
        exe=root/(label+'.exe')
        subprocess.run([str(csc),'/nologo','/target:exe','/main:LockTest','/out:'+str(exe),
          '/r:System.Windows.Forms.dll','/r:System.Drawing.dll','/r:System.Net.Http.dll',
          '/r:System.IO.Compression.dll','/r:System.IO.Compression.FileSystem.dll',
          str(root/'Launcher.cs'),str(root/'Harness.cs')],check=True,capture_output=True)
        profile=root/label;profile.mkdir()
        env=dict(os.environ,LOCALAPPDATA=str(profile),APPDATA=str(profile),TEMP=str(profile),TMP=str(profile),EXPECT_OLD='1' if label=='before' else '0')
        result=subprocess.run([str(exe)],env=env,capture_output=True,text=True,timeout=65)
        print(label,result.stdout,flush=True)
        assert result.returncode==0,result.stderr
        results[label]=result.stdout.splitlines()
        log=profile/'PDF Werkbank/Online-Updates/startup.log'
        if label=='after':
            assert log.read_text().count('ready_cleanup_deferred')==5
        assert not list(profile.rglob('*.failed'))
print(json.dumps(results,indent=2))
