using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Numerics;
using Microsoft.UI.Xaml.Media;
using System.Diagnostics;
using System.Security.Cryptography;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Windows.Storage.Pickers;

namespace Studio;

internal sealed partial class SetupWindow:Window
{
    sealed record Part(string Label,string Output,long Size,string Digest);
    static readonly string Work=Path.GetFullPath(Path.Combine(AppContext.BaseDirectory,".."));
    static readonly string[] Args=Environment.GetCommandLineArgs();
    static readonly bool Test=Args.Contains("--test-bundle"),Silent=Args.Contains("--silent");
    readonly string bundle=Args[Array.IndexOf(Args,"--install-bundle")+1];
    readonly long archiveSize=long.Parse(Args[Array.IndexOf(Args,"--install-bundle")+2]);
    readonly Part[] parts=JsonSerializer.Deserialize<Part[]>(File.ReadAllText(Path.Combine(Work,"bundle.json")));
    readonly WindowFrame frame;
    readonly TextBox path=new(){Header="Installation folder"};
    readonly ToggleSwitch shortcut=new(),startup=new(),advanced=new();
    readonly Button start=new(){Content="Install",MinWidth=106,Style=WindowFrame.Style("AccentButtonStyle")};
    readonly Button cancel=new(){Content="Cancel",MinWidth=100};
    readonly Button pause=new(){Content="Pause",MinWidth=100,Visibility=Visibility.Collapsed};
    readonly InfoBar error=new(){Severity=InfoBarSeverity.Error,IsClosable=true};
    readonly StackPanel preferences=new(){Spacing=12},progress=new(){Spacing=16,Visibility=Visibility.Collapsed};
    readonly TextBlock heading=Label("Install Auto Post Engine",25),hint=Label("",14);
    readonly TextBlock estimate=Label("",13);
    readonly Meter overall=new("Overall progress",14),component=new("Preparing files",12);

    readonly ManualResetEventSlim resume=new(true);
    CancellationTokenSource cancellation;
    bool active,committing,done;
    // Exercise the same animations on Windows build agents with effects disabled.
    readonly bool animate=Test||(!Silent&&new Windows.UI.ViewManagement.UISettings().AnimationsEnabled);
    bool logoStarted;

    internal static void Fail(Exception e){
        Environment.ExitCode=1;
        File.WriteAllText(Path.Combine(Work,"error.txt"),e.ToString());
    }
    static TextBlock Label(string text,int size)=>new(){Text=text,FontSize=size,TextWrapping=TextWrapping.Wrap,
        VerticalAlignment=VerticalAlignment.Center,FontWeight=size>16?Microsoft.UI.Text.FontWeights.SemiBold:Microsoft.UI.Text.FontWeights.Normal};
    static Grid Pair(FrameworkElement left,FrameworkElement right){
        var grid=new Grid{ColumnSpacing=16};
        grid.ColumnDefinitions.Add(new ColumnDefinition());
        grid.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
        grid.Children.Add(left);Grid.SetColumn(right,1);grid.Children.Add(right);
        return grid;
    }
    static Border Card(UIElement child)=>new(){Style=WindowFrame.Style("Tile"),Child=child};
    static Border Setting(string glyph,string name,ToggleSwitch toggle){
        toggle.OnContent=toggle.OffContent="";
        toggle.MinWidth=0;
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(toggle,name);
        var row=new StackPanel{Orientation=Orientation.Horizontal,Spacing=16};
        row.Children.Add(new Outline(glyph));
        row.Children.Add(Label(name,14));
        var card=Card(Pair(row,toggle));card.Padding=new Thickness(16,7,14,7);
        return card;
    }

    sealed class Meter {
        public readonly StackPanel View=new(){Spacing=9};
        readonly TextBlock title,pct=Label("0%",14);
        readonly Border track=new(){Style=WindowFrame.Style("Track"),Opacity=.32};
        readonly Border fill=new(){Style=WindowFrame.Style("Indicator"),HorizontalAlignment=HorizontalAlignment.Left,Width=0};
        readonly Grid bar=new();
        int target;
        public Meter(string text,int height){
            title=Label(text,14);
            bar.Height=height;
            track.CornerRadius=fill.CornerRadius=new CornerRadius(height/2d);
            bar.Children.Add(track);bar.Children.Add(fill);
            View.Children.Add(Pair(title,pct));View.Children.Add(bar);
            bar.SizeChanged+=(_,_)=>Draw(false,false);
            bar.Unloaded+=(_,_)=>Stop();
        }
        readonly Stopwatch timer=new();
        double from,to;
        void Stop(){
            if(timer.IsRunning)CompositionTarget.Rendering-=Tick;
            timer.Reset();
        }
        void Tick(object sender,object args){
            double t=Math.Min(1,timer.Elapsed.TotalMilliseconds/160);
            fill.Width=t==1?to:from+(to-from)*(1-Math.Pow(1-t,3));
            if(t==1)Stop();
        }
        void Draw(bool animate,bool reset){
            Stop();
            to=bar.ActualWidth*target/100d;
            // Keep both caps circular even below one diameter.
            if(to>0)to=Math.Min(bar.ActualWidth,Math.Max(bar.Height,to));
            from=reset?0:fill.Width;
            if(!animate||to==0||from==to){fill.Width=to;return;}
            fill.Width=Math.Max(bar.Height,from);
            from=fill.Width;
            timer.Start();
            CompositionTarget.Rendering+=Tick;
        }
        public void Update(string text,int value,bool animate=false){
            bool reset=title.Text!=text;
            if(!reset && value==target)return;
            title.Text=text;target=Math.Clamp(value,0,100);pct.Text=target+"%";
            Draw(animate,reset);
        }
        public void Check(){
            var p=title.TransformToVisual(bar).TransformPoint(new Windows.Foundation.Point(0,title.ActualHeight));
            if(p.Y>0 || bar.ActualWidth<50 || fill.ActualWidth>bar.ActualWidth+1 || fill.CornerRadius.TopLeft!=bar.Height/2 || (target==0 && fill.Width!=0))
                throw new InvalidOperationException("Invalid progress layout.");
        }
    }

    readonly ToggleSwitch launch=new(){IsOn=true};
    readonly TextBlock stage=Label("Step 1 of 3   ·   Choose options",13),detail=Label("",13),space=Label("",13);
    readonly Button remove=new(){Content="Uninstall"};
    async void Remove(string folder){
        string exe=Path.Combine(folder,"unins000.exe");
        if(!File.Exists(exe))return;
        var typing=new TextBox{Header="Type UNINSTALL to confirm"};
        var confirm=new ContentDialog{Title="Uninstall Auto Post Engine?",XamlRoot=frame.Root.XamlRoot,
            RequestedTheme=frame.Root.RequestedTheme,Content=new StackPanel{Spacing=12,Children={
                Label("Close Auto Post Engine first. Settings, accounts and videos will be kept. Use in-app uninstall to remove data.",14),typing}},
            PrimaryButtonText="Uninstall",CloseButtonText="Cancel",IsPrimaryButtonEnabled=false};
        typing.TextChanged+=(_,_)=>confirm.IsPrimaryButtonEnabled=typing.Text=="UNINSTALL";
        if(await confirm.ShowAsync()!=ContentDialogResult.Primary||typing.Text!="UNINSTALL")return;
        try{
            active=committing=true;start.IsEnabled=remove.IsEnabled=cancel.IsEnabled=false;
            heading.Text="Removing Auto Post Engine";
            using var process=Process.Start(new ProcessStartInfo(exe,"/VERYSILENT /NORESTART"){UseShellExecute=true});
            await process.WaitForExitAsync();
            if(process.ExitCode!=0||File.Exists(exe)||File.Exists(Path.Combine(folder,"AutoPostEngine.exe"))||File.Exists(Path.Combine(folder,"Engine.exe")))throw new IOException("Close the app and try again.");
            File.WriteAllText(Path.Combine(Work,"skip-launch"),"");done=true;Close();
        }catch(Exception ex){
            active=committing=false;start.IsEnabled=remove.IsEnabled=cancel.IsEnabled=true;
            error.Message=ex.Message;error.IsOpen=true;heading.Text="Uninstall needs attention";
        }
    }
    public SetupWindow(){
        string prior=Registry.GetValue(@"HKEY_CURRENT_USER\Software\x3studios\AutoPostEngine","Path",null) as string;
        string location=prior??Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"Programs","Auto Post Engine");
        ElementTheme theme=ElementTheme.Default;
        string appearance=Path.Combine(location,"appearance.txt");
        if(File.Exists(appearance))Enum.TryParse(File.ReadAllText(appearance),out theme);
        frame=new WindowFrame(this,"Auto Post Engine Setup",theme);
        if(AppWindow.Presenter is OverlappedPresenter p){p.IsMaximizable=false;p.IsResizable=false;}
        if(prior!=null){
            startup.IsOn=Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Run","AutoPostEngine",null)!=null;
            advanced.IsOn=Registry.GetValue(@"HKEY_CURRENT_USER\Software\x3studios\AutoPostEngine","Advanced",null) as string=="1";
            shortcut.IsOn=File.Exists(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory),"Auto Post Engine.lnk"));
        }
        hint.Opacity=.75;
        hint.Text="Version "+File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"VERSION")).Trim()+"   ·   Windows x64   ·   Offline setup";
        var browse=new Button{Content="Browse…",VerticalAlignment=VerticalAlignment.Bottom};
        foreach(var button in new[]{browse,start,pause,cancel,remove})button.MinHeight=44;
        browse.Click+=async(_,_)=>{
            var picker=new FolderPicker();picker.FileTypeFilter.Add("*");
            WinRT.Interop.InitializeWithWindow.Initialize(picker,WinRT.Interop.WindowNative.GetWindowHandle(this));
            var folder=await picker.PickSingleFolderAsync();
            if(folder!=null)path.Text=Path.GetFileName(folder.Path).Equals("Auto Post Engine",StringComparison.OrdinalIgnoreCase)?
                folder.Path:Path.Combine(folder.Path,"Auto Post Engine");
        };
        long required=long.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"required.txt")));
        remove.Click+=(_,_)=>Remove(location);
        path.TextChanged+=(_,_)=>{
            bool repair=File.Exists(Path.Combine(path.Text,"AutoPostEngine.exe"));
            start.Content=repair?"Repair or modify":"Install";
            remove.Visibility=repair&&prior!=null&&path.Text.Equals(location,StringComparison.OrdinalIgnoreCase)?Visibility.Visible:Visibility.Collapsed;
            space.Text=$"{Math.Ceiling(required/1048576d)} MB installed";
            try{
                var drive=new DriveInfo(Path.GetPathRoot(path.Text));
                if(drive.DriveType==DriveType.Fixed)space.Text+=$"   ·   {drive.AvailableFreeSpace/1073741824d:F1} GB available";
            }catch(Exception){}
            heading.Text=repair?"Repair or update":"Install Auto Post Engine";
        };
        path.Text=location;
        preferences.Children.Add(Card(new StackPanel{Spacing=6,Children={Pair(path,browse),space}}));
        var toggles=new StackPanel{Spacing=4};
        toggles.Children.Add(Setting("\uE7F4","Create a desktop shortcut",shortcut));
        toggles.Children.Add(Setting("\uE768","Launch at sign-in",startup));
        toggles.Children.Add(Setting("\uE713","Advanced mode",advanced));
        toggles.Children.Add(Setting("\uE8A7","Open after setup",launch));
        preferences.Children.Add(toggles);
        progress.Children.Add(Card(overall.View));progress.Children.Add(Card(component.View));progress.Children.Add(estimate);
        var content=new StackPanel{Spacing=16,Margin=new Thickness(24,10,24,16)};
        progress.Children.Add(new Expander{Header="Installation details",Content=detail,HorizontalAlignment=HorizontalAlignment.Stretch});
        var logo=new Image{Height=56,Width=56,Source=new Microsoft.UI.Xaml.Media.Imaging.BitmapImage(new Uri(Path.Combine(AppContext.BaseDirectory,"icon.png")))};
        if(animate)logo.Loaded+=(_,_)=>{
            var c=CompositionTarget.GetCompositorForCurrentThread();
            var zoom=c.CreateVector3KeyFrameAnimation();zoom.Target="Scale";zoom.Duration=TimeSpan.FromMilliseconds(240);
            zoom.InsertKeyFrame(0,new Vector3(.7f,.7f,1));zoom.InsertKeyFrame(1,Vector3.One);
            logo.CenterPoint=new Vector3(19,19,0);logo.StartAnimation(zoom);logoStarted=true;
        };
        content.Children.Add(Pair(heading,logo));content.Children.Add(stage);content.Children.Add(hint);content.Children.Add(error);
        content.Children.Add(preferences);content.Children.Add(progress);
        var footer=new StackPanel{Orientation=Orientation.Horizontal,Spacing=8,HorizontalAlignment=HorizontalAlignment.Right,Margin=new Thickness(24,12,24,20)};
        footer.Children.Add(remove);footer.Children.Add(start);footer.Children.Add(pause);footer.Children.Add(cancel);
        var surface=frame.Surface;
        surface.RowDefinitions.Add(new RowDefinition());surface.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        surface.Children.Add(new ScrollViewer{Content=content});Grid.SetRow(footer,1);surface.Children.Add(footer);

        pause.Click+=(_,_)=>{
            if(resume.IsSet){resume.Reset();pause.Content="Resume";heading.Text="Installation paused";}
            else{resume.Set();pause.Content="Pause";heading.Text="Installing Auto Post Engine";}
        };
        cancel.Click+=(_,_)=>{if(active&&!done)Cancel();else Close();};
        AppWindow.Closing+=(_,e)=>{if(active&&!done){e.Cancel=true;Cancel();}};
        start.Click+=async(_,_)=>await Run();
        frame.Root.Loaded+=async(_,_)=>{
            frame.Size(560,666,true);
            if(Test){
                await Task.Delay(300);
                if(!logoStarted){Fail(new InvalidOperationException("Setup logo animation was not exercised."));Close();return;}
            }
            if(Silent)await Run();
        };
        Activate();
        if(Silent&&!Test)AppWindow.Hide();
    }

    void Cancel(){
        if(committing)return;
        cancellation?.Cancel();resume.Set();
    }
    async Task Run(){
        if(active)return;
        try{
            var args=new ProcessStartInfo(Path.Combine(Work,"core.exe")){UseShellExecute=false,WorkingDirectory=Work};
            foreach(var a in new[]{"/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/SP-"})args.ArgumentList.Add(a);
            if(Test)args.ArgumentList.Add("/DIR="+Path.Combine(Path.GetDirectoryName(bundle),"smoke"));
            else if(!Silent){
                if(!Path.IsPathFullyQualified(path.Text))throw new IOException("Choose an absolute installation path.");
                var dir=Path.TrimEndingDirectorySeparator(Path.GetFullPath(path.Text.Trim()));
                if(dir==Path.GetPathRoot(dir)||Directory.Exists(dir)&&Directory.EnumerateFileSystemEntries(dir).Any()&&!File.Exists(Path.Combine(dir,"AutoPostEngine.exe")))
                    throw new IOException("Choose an empty folder or an existing Auto Post Engine installation.");
                args.ArgumentList.Add("/DIR="+dir);
                args.ArgumentList.Add("/TASKS="+(shortcut.IsOn?"desktopicon":"!desktopicon"));
                args.ArgumentList.Add("/SHORTCUT="+(shortcut.IsOn?"1":"0"));
                args.ArgumentList.Add("/ADVANCED="+(advanced.IsOn?"1":"0"));
                args.ArgumentList.Add("/STARTUP="+(startup.IsOn?"1":"0"));
            }
            stage.Text="Step 2 of 3   ·   Verify and unpack";
            remove.Visibility=Visibility.Collapsed;
            active=true;error.IsOpen=false;
            cancellation=new CancellationTokenSource();resume.Set();
            start.Visibility=preferences.Visibility=Visibility.Collapsed;
            pause.Visibility=progress.Visibility=Visibility.Visible;
            heading.Text="Installing Auto Post Engine";
            hint.Text="Your videos, accounts and preferences will be kept.";
            frame.Size(560,562,true);
            frame.Root.UpdateLayout();
            if(Test){
                foreach(var n in new[]{0,1,50,100,0,35,100}){
                    overall.Update("Overall progress",n,n!=0);component.Update("FFprobe media inspector",n,n!=0);
                    await Task.Delay(40);
                    frame.Root.UpdateLayout();overall.Check();component.Check();
                }
                overall.Update("Overall progress",0);
                component.Update("Preparing files",0);
            }

            var installedPath=Test?Path.Combine(Path.GetDirectoryName(bundle),"smoke"):path.Text;
            await Task.Run(()=>Unpack(cancellation.Token,installedPath));
            cancellation.Token.ThrowIfCancellationRequested();
            committing=true;pause.Visibility=Visibility.Collapsed;cancel.IsEnabled=false;
            stage.Text="Step 3 of 3   ·   Install";
            Set("Installing application files",85,0,"Finishing setup…");
            using var process=Process.Start(args);
            var clock=Stopwatch.StartNew();
            while(!process.HasExited){
                await Task.Delay(140);
                try{
                    if(int.TryParse(File.ReadAllText(Path.Combine(Work,"progress.txt")),out int pct)&&pct>0)
                        Set("Installing application files",85+Math.Min(14,pct*15/100),pct,
                            $"About {Math.Max(1,Math.Ceiling(clock.Elapsed.TotalSeconds*(100-pct)/pct))} seconds left");
                }catch(IOException){}
            }
            if(process.ExitCode!=0||!File.Exists(Path.Combine(Work,"location.txt")))throw new IOException("Windows setup failed with code "+process.ExitCode);
            Set("Installation complete",100,100,"Ready");
            hint.Text=launch.IsOn?"Choose Finish to open Auto Post Engine.":"Choose Finish to close setup.";
            stage.Text="Setup complete";
            heading.Text="Ready to go";
            if(!Silent||Test){
                cancel.Content="Finish";
                cancel.Style=WindowFrame.Style("AccentButtonStyle");
                cancel.Background=new SolidColorBrush(Windows.UI.Color.FromArgb(255,0,103,192));
                cancel.Foreground=new SolidColorBrush(Microsoft.UI.Colors.White);
                cancel.IsEnabled=true;
                done=true;
                frame.Root.UpdateLayout();
                if(Test && (cancel.ActualWidth<=0 || cancel.Background is not SolidColorBrush brush || brush.Color.B!=192))
                    throw new InvalidOperationException("Finish button did not render in blue.");
            }
            if(!Silent){
                if(!launch.IsOn)File.WriteAllText(Path.Combine(Work,"skip-launch"),"");
                cancel.Focus(FocusState.Programmatic);
                return;
            }
            await Task.Delay(420);
            done=true;Close();
        }catch(OperationCanceledException){active=false;Close();}
        catch(Exception e){
            active=committing=false;
            if(Silent){Fail(e);Close();return;}
            error.Message=e.Message;error.IsOpen=true;heading.Text="Setup needs attention";
            stage.Text="Step 1 of 3   ·   Choose options";

            progress.Visibility=pause.Visibility=Visibility.Collapsed;
            preferences.Visibility=start.Visibility=Visibility.Visible;cancel.IsEnabled=true;
            frame.Size(560,630,true);
        }finally{cancellation?.Dispose();}
    }
    void Set(string name,int total,int current,string eta){
        detail.Text=string.Join("\n",parts.Select(p=>$"{p.Label}   ·   {p.Size/1048576d:F1} MB"))+"\n"+name+"   ·   "+current+"%";
        overall.Update("Overall progress",total,animate);component.Update(name,current,animate && total!=100);estimate.Text=eta;
    }
    void Unpack(CancellationToken token,string installedPath){
        long size=parts.Sum(p=>p.Size),total=0;
        using var input=File.OpenRead(bundle);
        input.Position=input.Length-archiveSize-size;
        var clock=Stopwatch.StartNew();
        var buffer=new byte[131072];
        foreach(var part in parts){
            var temp=Path.Combine(Work,"payload.bin");
            var output=Path.Combine(Work,part.Output);
            if(part.Size==0){
                token.ThrowIfCancellationRequested();
                File.Copy(Path.Combine(installedPath,"bin",part.Output),output,true);
                using var local=File.OpenRead(output);
                if(!part.Digest.Equals(Convert.ToHexString(SHA256.HashData(local)),StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Installed tools changed. Run the full Setup.exe.");
                continue;
            }
            long read=0,last=-1;
            using(var dest=File.Create(temp))
            using(var hash=IncrementalHash.CreateHash(HashAlgorithmName.SHA256)){
                while(read<part.Size){
                    resume.Wait(token);token.ThrowIfCancellationRequested();
                    int count=input.Read(buffer,0,(int)Math.Min(part.Size-read,buffer.Length));
                    if(count<=0)throw new EndOfStreamException();
                    dest.Write(buffer,0,count);hash.AppendData(buffer,0,count);
                    read+=count;total+=count;
                    if(clock.ElapsedMilliseconds-last>60||read==part.Size){
                        last=clock.ElapsedMilliseconds;
                        int pct=(int)(100*read/part.Size),overallPct=(int)(85*total/size);
                        double speed=total/Math.Max(.1,clock.Elapsed.TotalSeconds);
                        string line=$"{speed/1048576:F1} MB/s   ·   {(size-total)/1048576d:F1} MB left   ·   About {Math.Ceiling((size-total)/speed+15)} seconds";
                        DispatcherQueue.TryEnqueue(()=>Set(part.Label,overallPct,pct,line));
                    }
                }
                if(!part.Digest.Equals(Convert.ToHexString(hash.GetHashAndReset()),StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Could not verify "+part.Label);
            }
            if(part.Output=="core.exe")File.Move(temp,output,true);
            else{
                using var gz=new GZipStream(File.OpenRead(temp),CompressionMode.Decompress);
                using var dest=File.Create(output);
                int count;
                while((count=gz.Read(buffer))>0){resume.Wait(token);token.ThrowIfCancellationRequested();dest.Write(buffer,0,count);}
            }
        }
        resume.Wait(token);
    }
}
