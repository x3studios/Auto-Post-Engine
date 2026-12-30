// Compiled with the Windows .NET Framework compiler. No runtime download needed.
using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

class Component {
    public string Label, Name, Output, Digest;
    public long Size;
    public Component(string label, string name, string output, long size, string digest) {
        Label=label; Name=name; Output=output; Size=size; Digest=digest;
    }
}
class Meter : Control {
    public int Percent;
    public Meter() {
        DoubleBuffered = ResizeRedraw = true;
        BackColor = Color.FromArgb(32,32,32);
    }
    static GraphicsPath Capsule(float width, float height) {
        var path = new GraphicsPath();
        path.AddArc(1, 1, height, height, 90, 180);
        path.AddArc(1 + width - height, 1, height, height, 270, 180);
        path.CloseFigure();
        return path;
    }
    protected override void OnPaint(PaintEventArgs e) {
        float w = Width - 2, h = Height - 2;
        if (h <= 0 || w < h) return;
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var track = Capsule(w,h))
        using (var brush = new SolidBrush(Color.FromArgb(68,68,68)))
            g.FillPath(brush,track);
        if (Percent <= 0) return;
        float fill = Math.Max(h, w * Math.Min(Percent,100) / 100f);
        using (var progress = Capsule(fill,h))
        using (var accent = new SolidBrush(Color.FromArgb(96,205,255)))
            g.FillPath(accent,progress);
    }
#if TEST
    public void Verify() {
        using (var bitmap = new Bitmap(Width,Height)) {
            foreach (int value in new int[]{0,1,50,100}) {
                Percent = value;
                DrawToBitmap(bitmap,ClientRectangle);
                if (bitmap.GetPixel(0,0).ToArgb() != BackColor.ToArgb() ||
                    (bitmap.GetPixel(Height/2,Height/2).B > 150) != (value > 0) ||
                    (bitmap.GetPixel(Width*3/4,Height/2).B > 150) != (value == 100))
                    throw new InvalidOperationException("Progress rendering failed");
            }
            Percent = 0;
        }
    }
#endif
}
class Setup : Form {
    const string Version = "@VERSION@";
    static readonly Component[] Files = { /*COMPONENTS*/ };
    readonly string directory = Path.Combine(Path.GetTempPath(), "APE-" + Guid.NewGuid().ToString("N"));
    readonly Meter main = new Meter(), part = new Meter();
    readonly Button cancel = new Button();
    readonly Label total, detail, eta, portion;
    readonly Stopwatch clock = new Stopwatch();
    readonly long size = Files.Sum(f=>f.Size);
    volatile bool abort, installing;
    bool finished;
    string installed;
    static bool silent;

    Label Caption(string text, int x, int y, int width, int fontSize) {
        var label = new Label {Text=text, Left=x, Top=y, Width=width, Height=32,
            Font=new Font("Segoe UI",fontSize), AutoEllipsis=true};
        Controls.Add(label);
        return label;
    }
    Setup() {
        Text="Auto Post Engine Setup";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition=FormStartPosition.CenterScreen;
        FormBorderStyle=FormBorderStyle.FixedSingle;
        MaximizeBox=false;
        AutoScaleMode=AutoScaleMode.Dpi;
        AutoScaleDimensions=new SizeF(96,96);
        BackColor=Color.FromArgb(32,32,32);
        ForeColor=Color.White;
        ClientSize=new Size(494,286);
        Controls.Add(new PictureBox {Image=Icon.ToBitmap(),SizeMode=PictureBoxSizeMode.Zoom,
            Left=28,Top=24,Width=32,Height=32});
        Caption("Installing Auto Post Engine",70,24,335,15);
        Caption("v"+Version,400,31,65,9).TextAlign=ContentAlignment.TopRight;
        Caption("Overall progress",28,81,300,10);
        total=Caption("0%",400,81,65,10);
        detail=Caption("Preparing downloads",28,149,370,10);
        portion=Caption("0%",400,149,65,10);
        portion.TextAlign=total.TextAlign=ContentAlignment.TopRight;
        main.SetBounds(28,108,437,18);
        part.SetBounds(28,176,437,16);
        Controls.AddRange(new Control[]{main,part});
        eta=Caption("Estimating time remaining…",28,231,311,9);
        eta.ForeColor=Color.Silver;
        cancel.SetBounds(353,220,112,36);
        cancel.BackColor=Color.FromArgb(48,48,48);
        cancel.FlatStyle=FlatStyle.Flat;
        cancel.FlatAppearance.BorderColor=Color.DimGray;
        cancel.Text="Cancel";
        cancel.Click+=(s,e)=>Close();
        Controls.Add(cancel);
        FormClosing+=(s,e)=> {
            if (!finished) { e.Cancel=true; if (!installing) {abort=true; cancel.Text="Cancelling…";} }
        };
        if (silent) {Opacity=0; ShowInTaskbar=false;}
        Shown+=async (s,e)=>await Run();
    }
    void UpdateBars(string label, int overall, int current, string remaining) {
        Invoke((Action)(()=> {
            total.Text=overall+"%"; portion.Text=current+"%"; detail.Text=label; eta.Text=remaining;
            main.Percent=overall; part.Percent=current;
            main.Invalidate(); part.Invalidate(); cancel.Enabled=!installing;
        }));
    }
    string Remaining(long bytes) {
        if (bytes<=0) return "Estimating time remaining…";
        double seconds=(size-bytes)*clock.Elapsed.TotalSeconds/bytes+15;
        return "About "+(seconds>60 ? Math.Ceiling(seconds/60)+" min" : Math.Ceiling(seconds)+" sec")+" remaining";
    }
    void CheckCancel() { if (abort) throw new OperationCanceledException(); }
    void Download(Component item, long previous) {
        string temp=Path.Combine(directory,item.Name);
        string output=Path.Combine(directory,item.Output);
        var request=WebRequest.Create(
#if TEST
            new Uri(Path.Combine(Application.StartupPath,item.Name))
#else
            new Uri("https://github.com/x3studios/Auto-Post-Engine/releases/download/v"+Version+"/"+item.Name)
#endif
        );
        request.Timeout=30000;
        var http=request as HttpWebRequest;
        if (http!=null) {http.UserAgent="AutoPostEngine-Setup/"+Version; http.ReadWriteTimeout=30000;}
        long done=0, last=-1;
        UpdateBars(item.Label,(int)(previous*85/size),0,Remaining(previous));
        using (var response=request.GetResponse())
        using (var src=response.GetResponseStream())
        using (var dst=File.Create(temp)) {
            var buffer=new byte[131072];
            int count;
            while ((count=src.Read(buffer,0,buffer.Length))>0) {
                CheckCancel();
                done+=count;
                if (done>item.Size) throw new InvalidDataException(item.Name);
                dst.Write(buffer,0,count);
                if (clock.ElapsedMilliseconds-last>70 || done==item.Size) {
                    last=clock.ElapsedMilliseconds;
                    UpdateBars(item.Label,(int)((previous+done)*85/size),(int)(done*100/item.Size),Remaining(previous+done));
                }
            }
        }
        using (var sha=SHA256.Create())
        using (var input=File.OpenRead(temp)) {
            var hash=BitConverter.ToString(sha.ComputeHash(input)).Replace("-","").ToLowerInvariant();
            if (done!=item.Size || hash!=item.Digest) throw new InvalidDataException("Verification failed for "+item.Name);
        }
        if (item.Name.EndsWith(".gz")) {
            using (var input=File.OpenRead(temp))
            using (var unpack=new GZipStream(input,CompressionMode.Decompress))
            using (var dst=File.Create(output)) unpack.CopyTo(dst);
        } else File.Move(temp,output);
    }
    void Install() {
        Directory.CreateDirectory(directory);
        clock.Restart();
        long previous=0;
        foreach (var file in Files) {
            CheckCancel();
            Download(file,previous);
            previous+=file.Size;
        }
        CheckCancel();
        installing=true;
        UpdateBars("Installing application files",85,0,"About 15 sec remaining");
        string args="/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-";
#if TEST
        args+=" /DIR=\""+Path.Combine(Application.StartupPath,"smoke")+"\"";
#endif
        using (var process=Process.Start(new ProcessStartInfo(Path.Combine(directory,"core.exe"),args)
            { UseShellExecute=false, WorkingDirectory=directory })) {
            var timer=Stopwatch.StartNew();
            while (!process.WaitForExit(150)) {
                int percent;
                try {
                    if (int.TryParse(File.ReadAllText(Path.Combine(directory,"progress.txt")),out percent) && percent>0)
                        UpdateBars("Installing application files",85+Math.Min(14,percent*15/100),percent,
                            "About "+Math.Max(1,Math.Ceiling(timer.Elapsed.TotalSeconds*(100-percent)/percent))+" sec remaining");
                } catch(IOException) {}
            }
            if (process.ExitCode!=0) throw new Exception("Windows setup returned "+process.ExitCode);
        }
        installed=Path.Combine(File.ReadAllText(Path.Combine(directory,"location.txt"),System.Text.Encoding.Default),"AutoPostEngine.exe");
        if (!File.Exists(installed)) throw new IOException("Could not locate the installed app.");
        UpdateBars("Installation complete",100,100,"Ready");
    }
    async Task Run() {
        bool retry;
        do {
        retry=false;
        try {
#if TEST
            main.Verify(); part.Verify();
#endif
            await Task.Run((Action)Install);
            await Task.Delay(500);
            if (!silent) Process.Start(installed);
            Environment.ExitCode=0;
        } catch(OperationCanceledException) {Environment.ExitCode=2;}
        catch(Exception e) {
            Environment.ExitCode=1;
#if TEST
            File.WriteAllText(Path.Combine(Application.StartupPath,"test-error.txt"),e.ToString());
#endif
            if (!silent && !abort && MessageBox.Show(this,e.Message+"\n\nTry again?",Text,MessageBoxButtons.RetryCancel,
                    MessageBoxIcon.Warning)==DialogResult.Retry) {
                installing=false; retry=true;
            }
        } finally { Cleanup(); }
        } while (retry);
        finished=true; Close();
    }
    void Cleanup() {try {Directory.Delete(directory,true);} catch(IOException) {} catch(UnauthorizedAccessException) {}}
    [STAThread] static void Main(string[] args) {
        silent=args.Any(a=>a.Equals("/VERYSILENT",StringComparison.OrdinalIgnoreCase));
        ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
        Application.EnableVisualStyles();
        Application.Run(new Setup());
    }
}
