"""Package one copy of the WinUI runtime for both setup and the desktop app."""
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile

root = Path("dist")
version = Path("VERSION").read_text().strip()
items = []
payloads = []
reuse = []
for binary, label in (("ffmpeg", "FFmpeg video encoder"), ("ffprobe", "FFprobe media inspector"), ("core", "Video engine and app files")):
    path = root / f"AutoPostEngine-{version}-{binary}.exe"
    if binary != "core":
        path = path.with_suffix(".gz")
        with open("bin/" + binary + ".exe", "rb") as src, gzip.open(path, "wb", compresslevel=9) as dst:
            shutil.copyfileobj(src, dst)
            src.seek(0)
            reuse.append(dict(Label=label, Output=binary+".exe", Size=0,
                              Digest=hashlib.file_digest(src, "sha256").hexdigest()))
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    payloads.append(path)
    items.append(dict(Label=label, Output=binary+".exe", Size=path.stat().st_size, Digest=digest))

desktop = root / "native"
installed = sum(f.stat().st_size for directory in (desktop,root/"AutoPostEngine")
                for f in directory.rglob("*") if f.is_file())
def package(items, payloads, tests):
    archive = root / "runtime.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as pack:
        for file in sorted(desktop.rglob("*")):
            if file.is_file():
                pack.write(file, file.relative_to(desktop))
        pack.writestr("bundle.json", json.dumps(items))
        pack.writestr("required.txt", str(installed))
    with archive.open("rb") as src:
        digest = hashlib.file_digest(src,"sha256").hexdigest()
    code = Path("installer/Online.cs").read_text(encoding="utf-8")
    code = code.replace("@LENGTH@", str(archive.stat().st_size)).replace("@DIGEST@", digest)
    (root / "Online.cs").write_text(code, encoding="utf-8-sig")
    compiler = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    for output in tests:
        test = output.startswith("Test")
        exe = root / f"AutoPostEngine-{version}-{output}.exe"
        subprocess.run([compiler, "/target:winexe", "/platform:x64", "/optimize+", r"/win32icon:installer\icon.ico",
                        "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
                        "/reference:System.Windows.Forms.dll", "/define:" + ("TEST" if test else "RELEASE"),
                        f"/out:{exe}", str(root / "Online.cs")], check=True)
        with exe.open("ab") as bundle:
            for path in payloads + [archive]:
                with path.open("rb") as part:
                    shutil.copyfileobj(part,bundle)

package(items, payloads, ["TestSetup","Setup"])
package(reuse + items[-1:], payloads[-1:], ["TestUpdate","Update"])
(root/"reuse.json").write_text(json.dumps({p["Output"]:p["Digest"] for p in reuse}))
