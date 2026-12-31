// Offline entry point. The WinUI setup screen and the installed application use
// one copy of the desktop runtime. Nothing is fetched from the network.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Security.Cryptography;
using System.Windows.Forms;

static class Bootstrap {
    [STAThread]
    static int Main(string[] args) {
        bool silent=args.Any(a=>a.Equals("/VERYSILENT",StringComparison.OrdinalIgnoreCase));
        string staging=Path.Combine(Path.GetTempPath(),"APE-"+Guid.NewGuid().ToString("N"));
        string desktop=Path.Combine(staging,"Desktop");
        string bundle=Application.ExecutablePath;
        string log=Path.Combine(Application.StartupPath,"test-error.txt");
        try {
            Directory.CreateDirectory(staging);
            string zip=Path.Combine(staging,"runtime.zip");
            using(var input=File.OpenRead(bundle))
            using(var output=File.Create(zip)) {
                input.Position=input.Length-@LENGTH@L;
                input.CopyTo(output);
            }
            using(var sha=SHA256.Create())
            using(var stream=File.OpenRead(zip)) {
                if(BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant()!="@DIGEST@")
                    throw new InvalidDataException("The desktop runtime could not be verified.");
            }
            ZipFile.ExtractToDirectory(zip,desktop);
            File.Move(Path.Combine(desktop,"bundle.json"),Path.Combine(staging,"bundle.json"));
            File.Delete(zip);
            string options="--install-bundle \""+bundle+"\" @LENGTH@"+(silent?" --silent":"");
#if TEST
            options+=" --test-bundle";
#endif
            using(var app=Process.Start(new ProcessStartInfo(Path.Combine(desktop,"AutoPostEngine.exe"),options)
                {UseShellExecute=false,WorkingDirectory=staging})) {
                app.WaitForExit();
                string error=Path.Combine(staging,"error.txt");
                if(File.Exists(error)) throw new Exception(File.ReadAllText(error));
                if(app.ExitCode!=0)return app.ExitCode;
            }
            if(File.Exists(Path.Combine(staging,"skip-launch")))return 0;
            string location=Path.Combine(staging,"location.txt");
            if(!File.Exists(location))return 2;
            if(!silent)Process.Start(Path.Combine(File.ReadAllText(location,System.Text.Encoding.Default),"AutoPostEngine.exe"));
            return 0;
        } catch(Exception e) {
#if TEST
            File.WriteAllText(log,e.ToString());
#endif
            if(!silent)MessageBox.Show(e.Message,"Auto Post Engine Setup",MessageBoxButtons.OK,MessageBoxIcon.Error);
            return 1;
        } finally {
            try {Directory.Delete(staging,true);} catch(IOException){} catch(UnauthorizedAccessException){}
        }
    }
}
