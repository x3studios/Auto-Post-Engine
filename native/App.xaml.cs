using System;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Animation;
using Microsoft.Windows.AppNotifications;
using Microsoft.Windows.AppNotifications.Builder;
using Windows.Graphics;

namespace Studio;

public partial class App : Application
{
    Window window;
    Mutex singleton;
    public App() {
        UnhandledException+=(_,e)=>{
            if(Environment.GetCommandLineArgs().Contains("--install-bundle"))SetupWindow.Fail(e.Exception);
            else try{
                var dir=Directory.CreateDirectory(Path.Combine(AppContext.BaseDirectory,".studio"));
                var frames=new StackTrace(e.Exception,false).GetFrames().Take(24).Select(f=>f.GetMethod()?.Name).ToArray();
                File.WriteAllText(Path.Combine(dir.FullName,"native-crash.json"),JsonSerializer.Serialize(new{utc=DateTime.UtcNow,error=e.Exception.GetType().Name,frames}));
            }catch(Exception){}
            if(Environment.GetCommandLineArgs().Contains("--smoke-test"))
                File.WriteAllText(Path.Combine(AppContext.BaseDirectory,"native-error.txt"),e.Exception.ToString());
        };
        InitializeComponent();
    }
    protected override void OnLaunched(LaunchActivatedEventArgs args)
    {
        if(Environment.GetCommandLineArgs().Contains("--install-bundle")){
            try{window=new SetupWindow();}
            catch(Exception error){SetupWindow.Fail(error);Exit();}
            return;
        }
        singleton=new Mutex(true,@"Local\x3studios.AutoPostEngine",out bool first);
        if (!first) { Shell.Forward(); Exit(); return; }
        try{ Shell.SetIdentity(); window=new Shell(); }
        catch(Exception error){
            if(Environment.GetCommandLineArgs().Contains("--smoke-test"))
                File.WriteAllText(Path.Combine(AppContext.BaseDirectory,"native-error.txt"),error.ToString());
            throw;
        }
    }
}

internal sealed partial class Shell : Window
{
    static readonly string Home=AppContext.BaseDirectory;
    internal static readonly string Wake=Path.Combine(Path.GetTempPath(),"AutoPostEngine.wake");
    readonly string root=Path.Combine(Home,".studio");
    readonly bool smoke=Environment.GetCommandLineArgs().Contains("--smoke-test");
    readonly bool hidden=Environment.GetCommandLineArgs().Contains("--tray");
    readonly Grid nav=new();
    readonly Grid host=new();
    readonly TextBlock status=Text("",13);
    readonly InfoBar info=new(){IsClosable=true};
    readonly DispatcherTimer clock=new(){Interval=TimeSpan.FromMilliseconds(400)};
    readonly string[] names={"Dashboard","Queue","Channels","Calendar","Analytics","History","Settings"};
    readonly string[] icons={"\uE80F","\uE714","\uE968","\uE787","\uE9D2","\uE81C","\uE713"};
    Process engine=new();
    readonly string themePath=Path.Combine(Home,"appearance.txt");
    JsonNode data;
    string last="",page="Dashboard",toast="",lastNotice="";
    int wake;
    bool quitting,registered;
    long sequence=DateTime.UtcNow.Ticks;
    DateTime heartbeat,started=DateTime.UtcNow;

    public Shell()
    {
        var theme=ElementTheme.Default;
        if(File.Exists(themePath))Enum.TryParse(File.ReadAllText(themePath),out theme);
        chrome=new WindowFrame(this,"Auto Post Engine",theme);
        chrome.Size(1160,810,true);
        chrome.Surface.Children.Add(nav);
        var body=new Grid{Padding=new Thickness(24,12,24,16),RowSpacing=8};
        foreach(var size in new[]{new GridLength(1,GridUnitType.Star),GridLength.Auto,GridLength.Auto})
            body.RowDefinitions.Add(new RowDefinition{Height=size});
        Grid.SetRow(info,2);body.Children.Add(info);
        var section=new Grid{RowSpacing=16};
        section.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});section.RowDefinitions.Add(new RowDefinition());
        var path=Row(heading,crumb);section.Children.Add(path);Grid.SetRow(host,1);section.Children.Add(host);
        body.Children.Add(section);
        Grid.SetRow(status,1); body.Children.Add(status);
        BuildChrome(body);
        ShowLogo();
        StartDesktop();
    }
    void StartEngine(){
        AppWindow.Closing+=(_,e)=>{
            RememberWindow();
            if(quitting) return;
            e.Cancel=true;
            if(data!=null && HasTray() && (Bool("tray")||Bool("busy"))){
                AppWindow.Hide();DesktopState();return;
            }
            else if(data!=null && Bool("busy")) Notice("Stop the batch before exiting.");
            else Quit();
        };
        Closed+=(_,_)=>{
            clock.Stop();
            if(registered) AppNotificationManager.Default.Unregister();
            StopEffects();
            if(detached) File.Delete(Path.Combine(root,"alive"));
        };
        if(!smoke){
            try{
                AppNotificationManager.Default.NotificationInvoked+=(_,e)=>DispatcherQueue.TryEnqueue(()=>Launch(new[]{"--page",e.Arguments.TryGetValue("page",out var dest)?dest:"Dashboard"}));
                AppNotificationManager.Default.Register();
                registered=true;
            }catch(Exception){registered=false;}
        }
        Directory.CreateDirectory(root);
        bool attached=false;
        try{
            var candidate=Process.GetProcessById(int.Parse(File.ReadAllText(Path.Combine(root,"engine.pid"))));
            if(string.Equals(candidate.MainModule.FileName,Path.Combine(Home,"Engine.exe"),StringComparison.OrdinalIgnoreCase)){
                engine=candidate;attached=true;
            }
        }catch(Exception){}
        if(!attached){
            File.Delete(Path.Combine(root,"state.json"));
            foreach(var file in Directory.GetFiles(root,"*.cmdjson")) File.Delete(file);
            engine.StartInfo=new ProcessStartInfo(Path.Combine(Home,"Engine.exe")){
                UseShellExecute=false,WorkingDirectory=Home,CreateNoWindow=true};
            engine.StartInfo.ArgumentList.Add("--bridge");
            engine.StartInfo.ArgumentList.Add(root);
            if(smoke) engine.StartInfo.ArgumentList.Add("--smoke-test");
            if(hidden) engine.StartInfo.ArgumentList.Add("--tray");
            engine.Start();
        }
        clock.Tick+=(_,_)=>Tick();
        clock.Start();
        Activate();
    }

    void ShowHome(){
        AppWindow.Show();
        if(AppWindow.Presenter is Microsoft.UI.Windowing.OverlappedPresenter p&&p.State==Microsoft.UI.Windowing.OverlappedPresenterState.Minimized)p.Restore();
        Activate();Go(0);
    }
    void Quit(){
        quitting=true;
        if(!engine.HasExited) Send("exit");
        else Close();
    }
    void Send(string action,string value="",object extra=null){
        var message=JsonSerializer.SerializeToNode(extra??new {})!.AsObject();
        message["action"]=action;message["value"]=value;
        var path=Path.Combine(root,(++sequence).ToString("D12"));
        File.WriteAllText(path, message.ToJsonString());
        File.Move(path,path+".cmdjson");
    }
    void Notice(string value){
        ToastActions(value);
        Reveal(info);
        info.Message=value;
        info.IsOpen=value.Length>0;
    }
    string S(string key)=>data[key]?.ToString()??"";
    string StatusMessage()=>S("status").Trim().Equals("Ready. Add a link to begin.",StringComparison.OrdinalIgnoreCase)?"":S("status");
    bool Bool(string key)=>data[key]?.GetValue<bool>()??false;
    JsonArray Items(string key)=>data[key].AsArray();
    DateTime lastWrite;
    bool reading;
    async void Tick(){
        if(reading)return;
        if(engine.HasExited){
            clock.Stop();
            if(engine.ExitCode!=0 || data==null){
                if(smoke) Environment.Exit(2);
                try{File.WriteAllText(Path.Combine(root,"worker-exit.json"),JsonSerializer.Serialize(new{utc=DateTime.UtcNow,code=engine.ExitCode}));}catch(Exception){}
                HideLogo();quitting=true;
                Notice("The video engine stopped. Restart to review your queue.");
                dismiss.Stop();
                info.ActionButton=Btn("Restart engine",()=>{
                    try{
                        foreach(var file in Directory.GetFiles(root,"*.cmdjson"))File.Delete(file);
                        File.Delete(Path.Combine(root,"state.json"));
                        var next=new ProcessStartInfo(Path.Combine(Home,"Engine.exe")){UseShellExecute=false,WorkingDirectory=Home,CreateNoWindow=true};
                        next.ArgumentList.Add("--bridge");next.ArgumentList.Add(root);
                        engine=Process.Start(next);
                        data=null;last="";lastWrite=default;started=DateTime.UtcNow;
                        quitting=false;info.IsOpen=false;clock.Start();
                    }catch(Exception){Notice("Restart failed. Reopen Auto Post Engine.");}
                });
                return;
            }
            quitting=true;Close();return;
        }
        if(quitting) return;
        try{
            if((DateTime.UtcNow-heartbeat).TotalSeconds>5){
                File.WriteAllText(Path.Combine(root,"alive"),"");
                heartbeat=DateTime.UtcNow;
                if(data!=null && !smoke) CheckConditions();
            }
            if(data!=null&&!smoke)Inbox();
            if(File.Exists(Wake)){File.Delete(Wake);ShowHome();}
            string file=Path.Combine(root,"state.json");
            if(!File.Exists(file)){
                if((DateTime.UtcNow-started).TotalSeconds>25){HideLogo();Notice("Still starting the video engine…");}
                return;
            }
            var modified=File.GetLastWriteTimeUtc(file);
            if(modified==lastWrite)return;
            reading=true;
            string raw;
            try{raw=await File.ReadAllTextAsync(file);}
            finally{reading=false;}
            if(quitting)return;
            lastWrite=modified;
            if(raw==last)return;
            last=raw;
            var old=data;
            var snapshot=JsonNode.Parse(raw);
            if(old==null&&logo!=null){
                reading=true;
                try{
                    if(!reduced&&!hidden){
                        var fade=new DoubleAnimation{From=1,To=0,Duration=new Duration(TimeSpan.FromMilliseconds(200))};
                        Storyboard.SetTarget(fade,logo);Storyboard.SetTargetProperty(fade,"Opacity");
                        var storyboard=new Storyboard();storyboard.Children.Add(fade);storyboard.Begin();
                        await System.Threading.Tasks.Task.Delay(220);
                    }
                    HideLogo();
                }finally{reading=false;}
                if(quitting)return;
            }
            data=snapshot;
            data["hasTray"]=HasTray();
            if(!smoke){
                if(old==null){
                    var args=Environment.GetCommandLineArgs().Skip(1).ToArray();
                    if(args.Length==2)Launch(args);
                    else if(!hidden&&On("mini")&&!Bool("first")&&File.Exists(Path.Combine(Home,"last-version.txt"))&&File.ReadAllText(Path.Combine(Home,"last-version.txt"))=="0.6.2")Mini();
                }
                DesktopState();UpdateChrome(old);
            }
            if(old==null && hidden && HasTray()) AppWindow.Hide();
            if(wake!=data["restore"].GetValue<int>()){wake=data["restore"].GetValue<int>();if(old!=null)ShowHome();}
            if(lastNotice!=S("notice")||(old?["noticeId"]?.ToString()??"")!=S("noticeId")){
                lastNotice=S("notice");
                if(lastNotice.Length>0)Notice(lastNotice);
            }
            status.Text=(Bool("busy")?S("percent")+"   ·   "+S("eta")+"   ":"")+StatusMessage();
            status.Visibility=status.Text.Length==0?Visibility.Collapsed:Visibility.Visible;
            if(toast!=S("toast") && S("toast").Length>0){
                toast=S("toast");
                string text=toast.Split('|',2)[1];
                try{
                    if(!registered)throw new InvalidOperationException();
                    AppNotificationManager.Default.Show(new AppNotificationBuilder().AddText("Auto Post Engine").AddText(text).AddButton(new AppNotificationButton("Open history").AddArgument("page","History")).BuildNotification());
                }catch(Exception){Notice(text);}
            }
            if(smoke){
                clock.Stop();
                foreach(string name in names){page=name;Render(false);host.UpdateLayout();}
                if(entries.Count!=names.Length+1||rail.Width!=Wide)throw new Exception("Navigation must stay expanded");
                Notice("Missing credentials");
                if(info.Severity!=InfoBarSeverity.Error||Grid.GetRow(info)!=2)throw new Exception("Invalid error toast");
                foreach(var glyph in icons.Append("\uE77B"))
                    if(!File.Exists(Outline.Asset(glyph).LocalPath))throw new Exception("Missing sidebar artwork");
                // Exercise populated lists and interrupted page transitions without submitting jobs.
                Items("queue").Add("https://example.invalid/preview");
                data["accounts"]["youtube · default · auto"]="Verified";
                data["playlists"]["Sample"]=JsonNode.Parse("[\"https://example.invalid/preview\"]");
                Items("history").Add(JsonNode.Parse("[\"https://example.invalid/preview\",\"Preview\",\"2026-01-01\",\"default\",\"Processed\",\"\",\"\"]"));
                Items("metrics").Add(JsonNode.Parse("[\"YouTube\",\"UI check\",\"2026-01-01 11:00\",12,1,0]"));
                Items("transfers").Add(JsonNode.Parse("""{"source":"https://example.invalid/preview","status":"Downloading","percent":25,"detail":"1 MB/s · ETA 00:10","paused":false}"""));
                var accountCheck=Column();
                FillAccounts(accountCheck);
                if(accountCheck.Children.Count!=1)throw new Exception("Account card missing");
                Items("holds").Add(JsonNode.Parse("[\"review\",\"youtube\",\"default\",1]"));
                data["options"]["advanced"]=true;
                foreach(int index in new[]{1,4,5,6,2,0,3,1}){
                    Go(index);host.UpdateLayout();
                    if(index==6){
                        if(sections.Count!=6)throw new Exception("Missing settings sections");
                        if(entrance.Count<7)throw new Exception("Settings entrance omitted rows");
                        for(int n=1;n<entrance.Count;n++)
                            if(entrance[n].delay<entrance[n-1].delay)throw new Exception("Out-of-order page fade");
                        foreach(var section in sections.Values)section.IsExpanded=true;
                        await System.Threading.Tasks.Task.Delay(360);
                        foreach(int width in new[]{390,740}){
                            host.Width=width;
                            host.UpdateLayout();
                            var body=(FrameworkElement)sections["Personalisation"].Content;
                            if(Locate(body,"Appearance") is not ComboBox editor ||
                                editor.Parent is not StackPanel actions || actions.Parent is not Grid row ||
                                row.ActualWidth<=0 || Grid.GetRow(actions)!=(width==390?1:0))
                                throw new Exception($"Settings editor layout failed at {width}");
                            foreach(var section in sections.Values){
                                var content=(StackPanel)section.Content;
                                if(content.ActualWidth<=0 || content.ActualWidth>width)
                                    throw new Exception($"Settings section overflow at {width}");
                                foreach(var line in ((StackPanel)content.Children[0]).Children.OfType<Grid>()){
                                    if(line.Children[1] is StackPanel controls && controls.ActualWidth>line.ActualWidth+1)
                                        throw new Exception($"Settings controls overflow at {width}");
                                }
                            }
                        }
                        host.Width=double.NaN;
                        foreach(var section in sections.Values)section.IsExpanded=false;
                    }
                    await System.Threading.Tasks.Task.Delay(45);
                }
                await System.Threading.Tasks.Task.Delay(550);
                if(entrance.Count!=0||heading.Opacity!=1)throw new Exception("Page fade did not settle");
                if(workspace.Margin.Left!=Wide || ((FrameworkElement)rail.Children[0]).Width!=Wide || page!="Queue")throw new Exception("Transition did not settle");

                if(indicators.Count(b=>b.Visibility==Visibility.Visible)!=1 || indicators[2].Visibility!=Visibility.Visible)
                    throw new Exception("Wrong active navigation marker");
                if(nav.ActualWidth>=960 && (rail.Width!=Wide||chrome.SearchArea.ActualWidth<300))
                    throw new Exception("Desktop navigation or search did not expand");
                if(find.Visibility!=Visibility.Collapsed)throw new Exception("Search opened unexpectedly");
                Search(true);nav.UpdateLayout();
                if(find.Visibility!=Visibility.Visible)throw new Exception("Search failed to expand");
                Search(false);
                if(searchButton.Height!=32 || miniButton.Height!=helpButton.Height)
                    throw new Exception("Title bar actions are misaligned");
                Mini();nav.UpdateLayout();
                if(AppWindow.Size.Width>500*chrome.Scale)throw new Exception("Mini mode constrained by full window minimum");
                if(compact.Visibility!=Visibility.Visible || chrome.Commands.Visibility!=Visibility.Visible ||
                   miniButton.Visibility!=Visibility.Visible || searchButton.Visibility!=Visibility.Collapsed)
                    throw new Exception("Mini mode lost its title bar");
                Pop(pauseMini);Pop(pauseMini);
                Mini();nav.UpdateLayout();
                Notice("Preferences saved");nav.UpdateLayout();
                Pop(info);Pop(info);
                await System.Threading.Tasks.Task.Delay(200);
                if(nav.Children[0].Visibility!=Visibility.Visible)throw new Exception("Full workspace did not return");
                Travel(true);Travel(false);
                if(page!="Queue")throw new Exception("History did not restore the queue");
                if(Matches("windows hello").FirstOrDefault()!="Windows Hello on launch")throw new Exception("Missing settings search result");
                RunCommand("Posting window");nav.UpdateLayout();
                if(page!="Calendar"||Locate(host,"Posting window")==null)throw new Exception("Calendar control missing");
                RunCommand("Windows Hello on launch");nav.UpdateLayout();
                if(!sections["Windows integration"].IsExpanded)throw new Exception("Settings search failed");
                File.WriteAllText(Path.Combine(Home,"smoke-ok"),"0.6.2");
                Quit();clock.Start();return;
            }
            string keys=page switch{
                "Queue"=>"accounts browser profile target queue busy paused edits pins playlists removed",
                "Calendar"=>"jobs profile metrics", "Settings"=>"visibility tray notify update youtube tiktok options offer versions",
                "Analytics"=>"metrics refreshed events posted failed audience","History"=>"events history holds",
                "Channels"=>"feeds pending",_=>"jobs feeds accounts identities browser profile history events holds queue busy paused posted failed images active profile"};
            if(old!=null&&page=="Queue"){
                RefreshPreviews(old);
                if(!JsonNode.DeepEquals(old["transfers"],data["transfers"]))ShowTransfers();
            }
            if(old==null || keys.Split(' ').Any(k=>!JsonNode.DeepEquals(old[k],data[k])))Render(old==null);
        }catch(IOException){}
        catch(Exception e) when(!smoke && (e is JsonException or InvalidOperationException or FormatException or ArgumentException)){
            lastWrite=default;last="";Notice("Could not read engine state. Retrying…");
        }
    }
    Image logo;
    void ShowLogo(){
        if(hidden)return;
        nav.Opacity=chrome.TitleRow.Opacity=0;
        nav.IsHitTestVisible=chrome.TitleRow.IsHitTestVisible=false;
        logo=new Image{Width=160,Height=160,HorizontalAlignment=HorizontalAlignment.Center,
            VerticalAlignment=VerticalAlignment.Center,
            Source=new Microsoft.UI.Xaml.Media.Imaging.BitmapImage(new Uri(Path.Combine(Home,"icon.png")))};
        Grid.SetRowSpan(logo,2);
        chrome.Root.Children.Add(logo);
    }
    void HideLogo(){
        if(logo==null)return;
        chrome.Root.Children.Remove(logo);logo=null;
        nav.IsHitTestVisible=chrome.TitleRow.IsHitTestVisible=true;
        nav.Opacity=chrome.TitleRow.Opacity=1;
        Reveal(nav);Reveal(chrome.TitleRow);
    }
    readonly TextBlock heading=Text("",28,true),crumb=Text("",17);
    void Render(bool animate){
        downloads=null;liveProgress=null;liveMessage=null;
        counters.Clear();
        previewUpdates.Clear();localSearch=null;
        var panel=Column();
        bool newHeading=heading.Text!=page;
        heading.Text=page;crumb.Text="";
        panel.HorizontalAlignment=HorizontalAlignment.Stretch;
        panel.Spacing=page=="Dashboard"?8:16;
        switch(page){
            case "Dashboard": Dashboard(panel);break;
            case "Queue": QueuePage(panel);break;
            case "Channels": Channels(panel);break;
            case "Calendar": CalendarPage(panel);break;
            case "Analytics": Analytics(panel);break;
            case "History": History(panel);break;
            default: Settings(panel);break;
        }
        var scroll=new ScrollViewer{Content=panel,HorizontalScrollMode=ScrollMode.Disabled,
            HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled};

        double offset=!animate && host.Children.FirstOrDefault() is ScrollViewer prev?prev.VerticalOffset:0;
        BeginEntrance(panel,animate,newHeading);
        host.Children.Clear();host.Children.Add(scroll);
        Animate(scroll,animate);
        if(offset>0)scroll.Loaded+=(_,_)=>scroll.ChangeView(null,offset,null,true);
    }
}
