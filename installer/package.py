"""Build the online installer manifest from the exact release payloads."""
import gzip
import hashlib
import pathlib
import shutil
import subprocess

root = pathlib.Path("dist")
version = pathlib.Path("VERSION").read_text().strip()
items = []
payloads = []
for binary, label in (("ffmpeg", "FFmpeg video encoder"), ("ffprobe", "FFprobe media inspector"), ("core", "Auto Post Engine and Windows UI")):
    name = f"AutoPostEngine-{version}-{binary}"
    if binary == "core":
        path = root / (name + ".exe")
    else:
        path = root / (name + ".gz")
        with open("bin/" + binary + ".exe", "rb") as src, gzip.open(path, "wb", compresslevel=6) as dst:
            shutil.copyfileobj(src, dst)
    with path.open("rb") as src:
        digest = hashlib.file_digest(src, "sha256").hexdigest()
    payloads.append(path)
    items.append(f'new Component("{label}", "{path.name}", "{binary}.exe", {path.stat().st_size}L, "{digest}")')
code = pathlib.Path("installer/Online.cs").read_text(encoding="utf-8")
code = code.replace("@VERSION@", version).replace("/*COMPONENTS*/", ",\n".join(items))
(root / "Online.cs").write_text(code, encoding="utf-8-sig")
compiler = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
for test in (True, False):
    output = "TestSetup" if test else "Setup"
    subprocess.run([compiler, "/target:winexe", "/platform:x64", "/optimize+", "/win32icon:installer\\icon.ico",
                    "/reference:System.Drawing.dll", "/reference:System.Windows.Forms.dll",
                    "/define:" + ("TEST" if test else "RELEASE"),
                    f"/out:dist\\AutoPostEngine-{version}-{output}.exe", "dist\\Online.cs"], check=True)
    # Single offline setup. Each appended payload is length-checked and hashed before use.
    with (root / f"AutoPostEngine-{version}-{output}.exe").open("ab") as bundle:
        for path in payloads:
            with path.open("rb") as part:
                shutil.copyfileobj(part, bundle)
