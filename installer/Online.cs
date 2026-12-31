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
    public int Target;
    public void Step() {
        int delta=Target-Percent;
        if (delta==0) return;
        Percent+=Math.Sign(delta)*Math.Max(1,Math.Abs(delta)/5);
        Invalidate();
    }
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
class FluentButton : Button {
    public bool Primary;
    bool hover;
    public FluentButton() { FlatStyle=FlatStyle.Flat; FlatAppearance.BorderSize=0; DoubleBuffered=true; }
    protected override void OnMouseEnter(EventArgs e) {base.OnMouseEnter(e); hover=true; Invalidate();}
    protected override void OnMouseLeave(EventArgs e) {base.OnMouseLeave(e); hover=false; Invalidate();}
    protected override void OnPaint(PaintEventArgs e) {
        var g=e.Graphics;
        g.Clear(Parent.BackColor);
        g.SmoothingMode=SmoothingMode.AntiAlias;
        using (var path=new GraphicsPath()) {
            int r=12,w=Width-2,h=Height-2;
            path.AddArc(1,1,r,r,180,90); path.AddArc(w-r,1,r,r,270,90);
            path.AddArc(w-r,h-r,r,r,0,90); path.AddArc(1,h-r,r,r,90,90); path.CloseFigure();
            using(var fill=new SolidBrush(Primary?Color.FromArgb(hover?130:96,205,255):
                    hover?Color.FromArgb(65,65,65):Color.FromArgb(49,49,49)))g.FillPath(fill,path);
            g.DrawPath(Focused?Pens.White:Pens.DimGray,path);
        }
        TextRenderer.DrawText(g,Text,Font,ClientRectangle,!Enabled?Color.Gray:Primary?Color.Black:Color.White,
            TextFormatFlags.VerticalCenter|TextFormatFlags.HorizontalCenter);
    }
}
class Setup : Form {
    const string Version = "@VERSION@";
    static readonly Component[] Files = { /*COMPONENTS*/ };
    readonly string directory = Path.Combine(Path.GetTempPath(), "APE-" + Guid.NewGuid().ToString("N"));
    readonly Meter main = new Meter(), part = new Meter();
    readonly FluentButton cancel=new FluentButton(), pause=new FluentButton(), start=new FluentButton{Primary=true};
    readonly TextBox folder=new TextBox();
    readonly CheckBox advanced=new CheckBox(), shortcut=new CheckBox(), startup=new CheckBox();
    readonly System.Windows.Forms.Timer animation=new System.Windows.Forms.Timer{Interval=16};
    volatile bool paused;
    bool running;
    string options="";
    readonly Label total, detail, eta, portion;
    readonly Stopwatch clock = new Stopwatch();
    readonly long size = Files.Sum(f=>f.Size);
    volatile bool abort, installing;
    bool finished;
    string installed;
    static bool silent;
    [Conditional("TEST")]
    static void LogStep(string text){
        File.AppendAllText(Path.Combine(Application.StartupPath,"test-steps.txt"),text+Environment.NewLine);
    }

    Label Caption(string text, int x, int y, int width, int fontSize) {
        var label = new Label {Text=text, Left=x, Top=y, Width=width, Height=24,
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
        SuspendLayout();
        Font=new Font("Segoe UI",10);
        ClientSize=new Size(540,425);
        Controls.Add(new PictureBox {Image=Icon.ToBitmap(),SizeMode=PictureBoxSizeMode.Zoom,
            Left=26,Top=20,Width=32,Height=32});
        Caption("Auto Post Engine",68,20,340,16).Height=36;
        Caption("v"+Version,410,26,100,10).TextAlign=ContentAlignment.TopRight;
        Caption("Installation folder",26,68,300,10);
        folder.SetBounds(28,96,376,30);
        folder.BackColor=Color.FromArgb(45,45,45); folder.ForeColor=Color.White;
        folder.BorderStyle=BorderStyle.FixedSingle;
        string prior=Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\x3studios\AutoPostEngine","Path","") as string;
        folder.Text=String.IsNullOrEmpty(prior)?Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Auto Post Engine"):prior;
        var browse=new FluentButton{Text="Browse…"};
        browse.SetBounds(414,91,98,35);
        browse.Click+=(s,e)=>{using(var dlg=new FolderBrowserDialog()){
            dlg.SelectedPath=folder.Text;
            if(dlg.ShowDialog()==DialogResult.OK) folder.Text=Path.Combine(dlg.SelectedPath,"Auto Post Engine");
        }};
        shortcut.Text="Desktop icon"; startup.Text="Launch at sign-in"; advanced.Text="Advanced mode";
        shortcut.SetBounds(28,139,140,30);startup.SetBounds(175,139,165,30);advanced.SetBounds(352,139,165,30);
        Controls.AddRange(new Control[]{folder,browse,shortcut,startup,advanced});
        Caption("Overall progress",26,190,310,10);
        total=Caption("0%",430,190,82,10);
        main.SetBounds(28,220,484,18);
        detail=Caption("Ready to install offline",26,253,395,10);
        portion=Caption("0%",430,253,82,10);
        portion.TextAlign=total.TextAlign=ContentAlignment.TopRight;
        part.SetBounds(28,283,484,16);
        Controls.AddRange(new Control[]{main,part});
        eta=Caption("Your videos and settings will be kept.",26,312,488,10);
        eta.ForeColor=Color.Silver;
        cancel.SetBounds(400,359,112,38);cancel.Text="Cancel";
        pause.SetBounds(273,359,115,38);pause.Text="Pause";pause.Visible=false;
        start.SetBounds(235,359,153,38);
        if(!String.IsNullOrEmpty(prior)){
            startup.Checked=Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run","AutoPostEngine",null)!=null;
            advanced.Checked=Microsoft.Win32.Registry.GetValue(@"HKEY_CURRENT_USER\Software\x3studios\AutoPostEngine","Advanced","0") as string=="1";
            shortcut.Checked=File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Auto Post Engine.lnk"));
        }
        Action refresh=()=>start.Text=File.Exists(Path.Combine(folder.Text,"AutoPostEngine.exe"))?"Repair / update":"Install";
        folder.TextChanged+=(s,e)=>refresh();refresh();
        Controls.AddRange(new Control[]{cancel,pause,start});
        animation.Tick+=(s,e)=>{main.Step();part.Step();};animation.Start();
        cancel.Click+=(s,e)=>Close();
        pause.Click+=(s,e)=>{
            paused=!paused;
            pause.Text=paused?"Resume":"Pause";
            if(paused)clock.Stop();else clock.Start();
        };
        FormClosing+=(s,e)=>{
            if (running && !finished) {e.Cancel=true; if(!installing){abort=true;paused=false;cancel.Text="Cancelling…";}}
        };
        start.Click+=async(s,e)=>{
            if(running)return;
            if(!silent){
                if(!Path.IsPathRooted(folder.Text)||folder.Text.Contains("\"")||folder.Text.TrimEnd('\\').Length<=3){
                    MessageBox.Show("Choose a dedicated installation folder.");return;
                }
                if(Directory.Exists(folder.Text) && Directory.EnumerateFileSystemEntries(folder.Text).Any() &&
                        !File.Exists(Path.Combine(folder.Text,"AutoPostEngine.exe"))){
                    MessageBox.Show("Choose an empty folder or your current Auto Post Engine folder."); return;
                }
                options=" /DIR=\""+folder.Text.TrimEnd('\\')+"\" /TASKS=\""+(shortcut.Checked?"desktopicon":"!desktopicon")+
                        "\" /ADVANCED="+(advanced.Checked?"1":"0")+" /STARTUP="+(startup.Checked?"1":"0");
            }
            running=true;
            foreach(Control c in new Control[]{folder,browse,shortcut,startup,advanced}) c.Enabled=false;
            start.Visible=false;pause.Visible=true;
            await Run();
        };
        ResumeLayout(true);
        if(silent){
            Opacity=0;ShowInTaskbar=false;
            Shown+=async (s,e)=>{running=true;await Run();};
        }
    }
    void UpdateBars(string label, int overall, int current, string remaining) {
        Invoke((Action)(()=> {
            total.Text=overall+"%"; portion.Text=current+"%"; detail.Text=label; eta.Text=remaining;
            main.Target=overall; part.Target=current; pause.Enabled=!installing;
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
        long done=0, last=-1;
        UpdateBars(item.Label,(int)(previous*85/size),0,Remaining(previous));
        using (var src=File.OpenRead(Application.ExecutablePath))
        using (var dst=File.Create(temp)) {
            src.Position=src.Length-size+previous;
            var buffer=new byte[131072];
            int count;
            while (done<item.Size && (count=src.Read(buffer,0,(int)Math.Min(buffer.Length,item.Size-done)))>0) {
                while(paused && !abort)Thread.Sleep(80);
                CheckCancel();
                done+=count;
                if (done>item.Size) throw new InvalidDataException(item.Name);
                dst.Write(buffer,0,count);
                if (clock.ElapsedMilliseconds-last>70 || done==item.Size) {
                    last=clock.ElapsedMilliseconds;
                    UpdateBars(item.Label,(int)((previous+done)*85/size),(int)(done*100/item.Size),Remaining(previous+done)+"   ·   "+((previous+done)/1048576.0/Math.Max(.1,clock.Elapsed.TotalSeconds)).ToString("F1")+" MB/s   ·   "+((size-previous-done)/1048576.0).ToString("F1")+" MB left");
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
            LogStep(file.Label);
            Download(file,previous);
            previous+=file.Size;
        }
        CheckCancel();
        while(paused && !abort)Thread.Sleep(80);
        CheckCancel();
        installing=true;
        UpdateBars("Installing application files",85,0,"About 15 sec remaining");
        string args="/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP-"+options;
#if TEST
        args+=" /DIR=\""+Path.Combine(Application.StartupPath,"smoke")+"\"";
#endif
        LogStep("Running installer");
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
        LogStep("Checking install location");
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
            LogStep("Rendering");
            main.Verify(); part.Verify();
            foreach(Control c in Controls) if(c is Label && (c.Bounds.IntersectsWith(main.Bounds)||c.Bounds.IntersectsWith(part.Bounds))) throw new Exception("Installer text overlaps meter");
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
        animation.Stop(); finished=true; Close();
    }
    void Cleanup() {try {Directory.Delete(directory,true);} catch(IOException) {} catch(UnauthorizedAccessException) {}}
    [STAThread] static void Main(string[] args) {
        silent=args.Any(a=>a.Equals("/VERYSILENT",StringComparison.OrdinalIgnoreCase));
        ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
        LogStep("Starting");
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        Application.EnableVisualStyles();
        try{ Application.Run(new Setup()); }
        catch(Exception e){
            LogStep(e.ToString());
            if(!silent)MessageBox.Show(e.Message,"Setup failed");
            Environment.ExitCode=1;
        }
    }
}
