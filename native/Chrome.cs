using System;
using System.Linq;
using System.IO;
using System.Diagnostics;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Runtime.InteropServices;
using System.Numerics;
using Microsoft.UI.Composition;
using Microsoft.UI.Xaml.Hosting;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Controls.Primitives;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Microsoft.UI.Windowing;
using Windows.ApplicationModel.DataTransfer;
using Windows.Networking.Connectivity;
using Windows.System.Power;
using Windows.Graphics;

namespace Studio;
internal sealed partial class Shell
{
    readonly WindowFrame chrome;
    readonly List<Border> indicators=new();
    readonly AutoSuggestBox find=new(){PlaceholderText="Find a page or setting   ·   Ctrl+K",VerticalAlignment=VerticalAlignment.Center,Visibility=Visibility.Collapsed};
    Button backButton,searchButton,miniButton,helpButton,pauseMini;
    SizeInt32 savedSize;
    bool maximized;
    readonly TextBlock miniHeading=Text("Ready",16,true),miniPct=Accent("",15),miniEta=Text("",12);
    readonly Grid rail=new(){Width=Wide,HorizontalAlignment=HorizontalAlignment.Left};
    readonly List<Button> entries=new();
    readonly Stopwatch counterTime=new();
    readonly Dictionary<string,double> starts=new();
    bool counting;
    readonly ResizeMotion railMotion=new();
    readonly TextBlock profileTitle=Text("Accounts",14,true),profileDetail=Text("Connect a service",13);
    readonly Outline avatar=new("\uE77B",56);
    Button railToggle;
    bool autoCompact;
    bool searching;
    Grid workspace;
    const int Wide=300,Narrow=64;
    readonly DispatcherTimer dismiss=new(){Interval=TimeSpan.FromSeconds(7)};
    readonly Dictionary<string,double> counts=new();
    readonly Dictionary<string,(TextBlock label,int goal)> counters=new();
    TextBlock updateStatus=Text("",13);
    Button checkUpdates;
    void RefreshUpdateButton(){
        if(checkUpdates==null)return;
        int wait=data["checkWait"]?.GetValue<int>()??0;
        bool checking=data["checking"]?.GetValue<bool>()??false;
        checkUpdates.IsEnabled=!checking&&wait==0;
        checkUpdates.Content=checking?"Checking…":wait>0?$"Check again in {wait}s":"Check for updates";
    }
    readonly TextBlock miniText=Text("",15,true);
    readonly ProgressBar miniProgress=new(){Minimum=0,Maximum=100};
    readonly Grid compact=new(){Padding=new Thickness(16),Visibility=Visibility.Collapsed};
    int goal=Wide;
    bool detached,mini,reduced,dialog,guardShown;

    string condition="",lastClipboard="";

    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint flags);
    bool Advanced=>data["options"]["advanced"].GetValue<bool>();
    bool Option(string key)=>data["options"][key].GetValue<bool>();
    void BuildChrome(Grid body){
        reduced=!smoke&&!new Windows.UI.ViewManagement.UISettings().AnimationsEnabled;
        backButton=WindowFrame.IconButton("\uE72B","Back",()=>Travel(true));
        backButton.IsEnabled=false;
        searchButton=WindowFrame.IconButton("\uE721","Search",()=>Search(!searching));
        miniButton=WindowFrame.IconButton("\uE8A7","Mini mode",Mini);
        helpButton=WindowFrame.IconButton("\uE897","Help",()=>Help(""));
        chrome.Leading.Children.Add(backButton);
        chrome.SearchArea.Children.Add(searchButton);
        chrome.SearchArea.Children.Add(find);
        searchButton.ClearValue(FrameworkElement.WidthProperty);
        searchButton.HorizontalAlignment=HorizontalAlignment.Stretch;
        searchButton.HorizontalContentAlignment=HorizontalAlignment.Left;
        searchButton.Height=32;searchButton.CornerRadius=new CornerRadius(16);
        searchButton.Style=StyleFor("SelectedEntry");
        searchButton.Padding=new Thickness(12,0,12,0);
        searchButton.Content=Row(new Outline("\uE721",18),Text("Find a page or setting",14));
        ToolTipService.SetToolTip(searchButton,"Search (Ctrl+K)");
        find.CornerRadius=new CornerRadius(16);
        chrome.Commands.Children.Add(miniButton);chrome.Commands.Children.Add(helpButton);
        find.KeyDown+=(_,e)=>{
            if(e.Key==Windows.System.VirtualKey.Escape){Search(false);searchButton.Focus(FocusState.Keyboard);e.Handled=true;}
        };
        find.LostFocus+=(_,_)=>DispatcherQueue.TryEnqueue(()=>{
            if(find.FocusState==FocusState.Unfocused && !find.IsSuggestionListOpen &&
               searchButton.FocusState==FocusState.Unfocused)Search(false);
        });

        find.TextChanged+=(_,e)=>{if(data!=null&&e.Reason==AutoSuggestionBoxTextChangeReason.UserInput)
            find.ItemsSource=Matches(find.Text).ToArray();};
        find.QuerySubmitted+=(_,e)=>{
            if(data==null||string.IsNullOrWhiteSpace(e.QueryText)&&e.ChosenSuggestion==null)return;
            var query=e.ChosenSuggestion?.ToString()??Matches(e.QueryText).FirstOrDefault()??e.QueryText;
            Search(false);
            int idx=Array.FindIndex(names,x=>x.Equals(query,StringComparison.OrdinalIgnoreCase));
            if(RunCommand(query)){}else if(idx>=0)Go(idx);else if(query=="Accounts")Accounts();else if(query=="Mini mode")Mini();
            else if(query=="What’s new")Changes();else Help(query=="Help"?"":query);
        };
        var split=new Grid();
        workspace=body;
        body.Margin=new Thickness(Wide,0,0,0);
        body.Background=new SolidColorBrush(Microsoft.UI.Colors.Transparent);
        split.Children.Add(rail);split.Children.Add(body);
        var list=Column();list.Spacing=4;list.Margin=new Thickness(8,8,8,10);
        rail.Children.Add(new ScrollViewer{VerticalScrollBarVisibility=ScrollBarVisibility.Hidden,Width=Wide,Content=list,HorizontalScrollMode=ScrollMode.Disabled,
            HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled});
        void Entry(string icon,string text,Action click){
            var button=Btn("",click);
            button.HorizontalAlignment=HorizontalAlignment.Stretch;button.HorizontalContentAlignment=HorizontalAlignment.Left;
            button.Padding=new Thickness(8,0,8,0);button.VerticalAlignment=VerticalAlignment.Center;button.MinHeight=36;button.Height=36;button.Style=StyleFor("ChromeButton");
            var caption=Text(text);caption.TextWrapping=TextWrapping.NoWrap;
            var row=Row(new Outline(icon),caption);row.Spacing=12;
            button.Content=row;
            ToolTipService.SetToolTip(button,new ToolTip{Content=text,Placement=PlacementMode.Right});
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(button,text);
            var indicator=new Border{Style=StyleFor("Indicator"),Width=3,Height=18,IsHitTestVisible=false,
                HorizontalAlignment=HorizontalAlignment.Left,VerticalAlignment=VerticalAlignment.Center,Visibility=Visibility.Collapsed};
            var item=new Grid();item.Children.Add(button);item.Children.Add(indicator);
            list.Children.Add(item);entries.Add(button);indicators.Add(indicator);
        }
        Entry("\uE77B","Accounts",()=>{if(data!=null)Accounts();});
        var identity=Column(profileTitle,profileDetail);
        identity.Spacing=2;identity.VerticalAlignment=VerticalAlignment.Center;
        entries[0].Content=Row(avatar,identity);
        entries[0].Height=80;entries[0].Margin=new Thickness(0,0,0,12);
        for(int i=0;i<names.Length;i++){int index=i;Entry(icons[i],names[i],()=>Go(index));}
        railToggle=WindowFrame.IconButton("\uE700","Collapse sidebar",()=>{
            if(data==null)return;
            autoCompact=false;
            SetRail(goal==Wide?Narrow:Wide);
            Save("compactSidebar",goal==Narrow?"true":"false");
        });
        chrome.Leading.Children.Add(railToggle);
        nav.Children.Add(split);nav.Children.Add(compact);
        nav.SizeChanged+=(_,e)=>{
            if(mini||e.NewSize.Width<=0)return;
            if(e.NewSize.Width<960&&goal==Wide){autoCompact=true;SetRail(Narrow);}
            else if(e.NewSize.Width>=960&&autoCompact){
                autoCompact=false;
                if(!On("compactSidebar"))SetRail(Wide);
            }
        };
        BuildMini();

        dismiss.Tick+=(_,_)=>Dismiss();
        if(File.Exists(Path.Combine(Home,"accent.txt")))ApplyAccent(File.ReadAllText(Path.Combine(Home,"accent.txt")));
        Go(0);
        if(!smoke)Clipboard.ContentChanged+=ClipboardChanged;
    }
    void Search(bool open){
        if(open&&data==null)return;
        if(!open&&!searching)return;
        searching=open;
        if(!open){find.IsSuggestionListOpen=false;find.Text="";}
        find.Visibility=open?Visibility.Visible:Visibility.Collapsed;
        searchButton.Visibility=open||mini?Visibility.Collapsed:Visibility.Visible;
        if(open)Reveal(find);
        if(open){
            find.ItemsSource=Commands().ToArray();find.Focus(FocusState.Programmatic);
            find.IsSuggestionListOpen=true;
        }
    }
    void Go(int i){
        int previous=Array.IndexOf(names,page);
        if(data!=null&&previous!=i){
            if(!replay){back.Push(previous);forward.Clear();}
            if(i!=0)Save("last",names[i]);
            if(!reduced){
                var marker=indicators[i+1];
                var c=CompositionTarget.GetCompositorForCurrentThread();
                var slide=c.CreateVector3KeyFrameAnimation();slide.Target="Translation";
                marker.CenterPoint=new Vector3(1.5f,9,0);
                float distance=(previous-i)*(float)(entries[1].Height+4);
                slide.InsertKeyFrame(0,new Vector3(0,distance,0));
                slide.InsertKeyFrame(.38f,new Vector3(0,distance*.36f,0));
                var stretch=c.CreateVector3KeyFrameAnimation();
                stretch.Target="Scale";
                stretch.InsertKeyFrame(0,Vector3.One);
                stretch.InsertKeyFrame(.32f,new Vector3(1,Math.Min(3f,1+Math.Abs(distance)/96f),1));
                stretch.InsertKeyFrame(1,Vector3.One,Ease(c));
                stretch.Duration=TimeSpan.FromMilliseconds(240);
                marker.StartAnimation(stretch);
                slide.InsertKeyFrame(1,Vector3.Zero,Ease(c));
                slide.Duration=TimeSpan.FromMilliseconds(200);marker.StartAnimation(slide);
            }
        }
        backButton.Visibility=mini?Visibility.Collapsed:Visibility.Visible;
        backButton.IsEnabled=back.Count>0;
        if(back.Count>0){
            var hint="Back to "+names[back.Peek()]+"  (Alt+Left)";
            ToolTipService.SetToolTip(backButton,hint);
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(backButton,hint);
        }
        page=names[i];
        for(int n=0;n<entries.Count;n++){
            bool selected=n==i+1;
            entries[n].Style=StyleFor(selected?"SelectedEntry":"ChromeButton");
            indicators[n].Visibility=selected?Visibility.Visible:Visibility.Collapsed;
        }
        if(data!=null)Render(true);
    }
    static CubicBezierEasingFunction Ease(Compositor compositor)=>
        compositor.CreateCubicBezierEasingFunction(new Vector2(.16f,1f),new Vector2(.3f,1f));

    void SetRail(int width){
        if(width==goal)return;
        goal=width;
        var hint=width==Narrow?"Expand sidebar":"Collapse sidebar";
        ToolTipService.SetToolTip(railToggle,hint);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(railToggle,hint);

        railMotion.Run(rail.Width,width,reduced,w=>{
            rail.Width=((FrameworkElement)rail.Children[0]).Width=w;
            workspace.Margin=new Thickness(w,0,0,0);
            foreach(var button in entries){
                var label=(FrameworkElement)((StackPanel)button.Content).Children[1];
                double t=Math.Clamp((w-Narrow)/(Wide-Narrow),0,1);
                bool account=button==entries[0];
                button.Height=48+(account?32:-12)*t;
                button.Width=w==Narrow?48:double.NaN;
                button.HorizontalContentAlignment=w==Narrow?HorizontalAlignment.Center:HorizontalAlignment.Left;
                if(account)avatar.Width=avatar.Height=32+24*t;
                label.Visibility=w<=Narrow+16?Visibility.Collapsed:Visibility.Visible;
                label.Opacity=Math.Clamp((w-Narrow-48)/96,0,1);
                label.MaxWidth=Math.Max(0,w-Narrow-12);
            }
        });
    }

    void Animate(ScrollViewer viewer,bool enabled){
        if(enabled && !reduced && AppWindow.IsVisible){
            var c=CompositionTarget.GetCompositorForCurrentThread();
            var slide=c.CreateVector3KeyFrameAnimation();
            slide.Target="Translation";
            slide.InsertKeyFrame(0,new Vector3(20*direction,direction==0?10:0,0));
            if(direction!=0)slide.InsertKeyFrame(.4f,new Vector3(7*direction,-3,0));
            slide.InsertKeyFrame(1,Vector3.Zero,Ease(c));
            slide.Duration=TimeSpan.FromMilliseconds(210);
            viewer.StartAnimation(slide);
        }
        StopCounting();
        if(counters.Count==0||!AppWindow.IsVisible||mini)return;
        starts.Clear();
        foreach(var key in counters.Keys)starts[key]=counts.GetValueOrDefault(key);
        counterTime.Restart();
        counting=true;
        CompositionTarget.Rendering+=CountFrame;
        CountFrame(null,null);
    }
    void StopCounting(){
        if(counting)CompositionTarget.Rendering-=CountFrame;
        counting=false;
        counterTime.Stop();
    }
    void CountFrame(object sender,object args){
        double t=reduced?1:Math.Min(1,counterTime.Elapsed.TotalMilliseconds/320);
        double progress=1-Math.Pow(1-t,3);
        bool complete=true;
        foreach(var (key,item) in counters){
            var value=starts[key]+(item.goal-starts[key])*progress;
            counts[key]=value;
            string text=Math.Round(value).ToString("N0");
            if(item.label.Text!=text)item.label.Text=text;
            if(value!=item.goal)complete=false;
        }
        if(t>=1||complete)StopCounting();
    }
    void BuildMini(){
        miniText.FontSize=13;miniText.Opacity=.78;miniText.FontWeight=Microsoft.UI.Text.FontWeights.Normal;
        miniText.MaxLines=2;miniText.TextTrimming=TextTrimming.CharacterEllipsis;
        var head=Split(miniHeading,miniPct);
        head.ColumnDefinitions[1].Width=GridLength.Auto;
        pauseMini=WindowFrame.IconButton("\uE769","Pause",()=>Send("pause"));
        var line=Split(miniEta,pauseMini);line.ColumnDefinitions[1].Width=GridLength.Auto;
        var panel=Column(head,miniText,miniProgress,line);
        panel.Spacing=10;
        compact.Padding=new Thickness(14,2,14,14);
        compact.Children.Add(Tile(panel));
    }
    void RefreshMini(){
        bool busy=Bool("busy"),paused=Bool("paused");
        miniHeading.Text=!busy?"Ready":paused?"Paused":"Batch in progress";
        miniText.Text=S("status");
        miniPct.Text=busy?S("percent"):"";
        miniEta.Text=busy&&!paused&&S("eta")!=""?S("eta"):Items("queue").Count+" in queue";
        miniProgress.Value=int.TryParse(S("percent").TrimEnd('%'),out int n)?Math.Clamp(n,0,100):0;
        miniProgress.Opacity=paused ? .55 : 1;
        pauseMini.IsEnabled=busy;
        if(((Outline)pauseMini.Content).Glyph!=(paused?"\uE768":"\uE769"))Pop(pauseMini);
        ((Outline)pauseMini.Content).Set(paused?"\uE768":"\uE769");
        ToolTipService.SetToolTip(pauseMini,paused?"Resume":"Pause");
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(pauseMini,paused?"Resume":"Pause");
    }
    void Mini(){
        if(data==null)return;
        Search(false);mini=!mini;
        var p=AppWindow.Presenter as OverlappedPresenter;
        if(mini){
            maximized=p?.State==OverlappedPresenterState.Maximized;
            if(maximized)p.Restore();
            savedSize=AppWindow.Size;
        }
        nav.Children[0].Visibility=mini?Visibility.Collapsed:Visibility.Visible;
        compact.Visibility=mini?Visibility.Visible:Visibility.Collapsed;
        backButton.Visibility=mini?Visibility.Collapsed:Visibility.Visible;
        backButton.IsEnabled=back.Count>0;
        railToggle.Visibility=chrome.SearchArea.Visibility=searchButton.Visibility=helpButton.Visibility=mini?Visibility.Collapsed:Visibility.Visible;
        ((Outline)miniButton.Content).Set(mini?"\uE740":"\uE8A7");
        string label=mini?"Full window":"Mini mode";
        ToolTipService.SetToolTip(miniButton,label);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(miniButton,label);
        if(p!=null){p.IsAlwaysOnTop=mini;p.IsMaximizable=!mini;p.IsResizable=!mini;}
        Reveal(mini?compact:workspace);
        if(mini){RefreshMini();chrome.Size(426,240);}
        else{AppWindow.Resize(savedSize);if(maximized)p?.Maximize();}
    }
    static void Copy(string text){
        var pack=new DataPackage();pack.SetText(text);Clipboard.SetContent(pack);
    }
    async void ClipboardChanged(object sender,object e){
        if(data==null||!Option("clipboard"))return;
        try{
            var clip=Clipboard.GetContent();if(!clip.Contains(StandardDataFormats.Text))return;
            string text=(await clip.GetTextAsync()).Trim();
            if(!Uri.TryCreate(text,UriKind.Absolute,out var link)||link.Scheme!="https"||text==lastClipboard)return;
            lastClipboard=text;Notice("Link detected   ·   "+link.Host);
            info.ActionButton=Btn("Add to queue",()=>Send("add",text));
        }catch(Exception){}
    }
    void ToastActions(string text){
        dismiss.Stop();dismiss.Start();
        info.Severity=text.Contains("failed",StringComparison.OrdinalIgnoreCase)?InfoBarSeverity.Error:
            text.Contains("saved")||text.Contains("verified")||text.Contains("Restored")?InfoBarSeverity.Success:InfoBarSeverity.Informational;
        info.ActionButton=text.Contains("removed from queue")?Btn("Undo",()=>Send("undo")):
            Btn("Copy details",()=>Copy(text));
        if(info.Severity==InfoBarSeverity.Success && !reduced){
            info.IconSource=new BitmapIconSource{UriSource=Outline.Asset("\uE73E"),ShowAsMonochrome=false};
            DispatcherQueue.TryEnqueue(()=>Pop(info));
        }else info.IconSource=null;
    }
    void CheckConditions(){
        try{
            var cost=NetworkInformation.GetInternetConnectionProfile()?.GetConnectionCost();
            bool low=PowerManager.BatteryStatus==BatteryStatus.Discharging&&PowerManager.RemainingChargePercent<20;
            string reason=low?"Battery below 20%":cost!=null && (cost.NetworkCostType==NetworkCostType.Fixed ||
                cost.NetworkCostType==NetworkCostType.Variable ||cost.Roaming)?"Metered connection":"";
            if(condition!=reason){condition=reason;Send("conditions",condition);}
        }catch(Exception){}
    }
    async void UpdateChrome(JsonNode old){
        profileTitle.Text=S("profile")=="default"?"Default account":"Account "+S("profile");
        profileDetail.Text=S("target")=="none"?"Connect a service":Label(S("target"));
        updateStatus.Text=S("updateText");
        RefreshUpdateButton();
        RefreshMini();
        int n=(int)miniProgress.Value;
        if(liveProgress!=null){
            if(liveProgress.Value!=n)liveProgress.Value=n;
            liveMessage.Text=LiveText();
        }
        SetThreadExecutionState(Bool("busy")&&Option("awake")?0x80000001u:0x80000000u);
        TaskProgress(Bool("busy"),n);
        if(old!=null && data["free"].GetValue<double>()<Math.Max(2,data["forecast"].GetValue<double>()) &&
             old["free"].GetValue<double>()>=Math.Max(2,old["forecast"].GetValue<double>()))
            Notice("Low storage. Free space before starting a batch.");
        if(old==null){
            CheckConditions();
            if(data["free"].GetValue<double>()<Math.Max(2,data["forecast"].GetValue<double>()))Notice("Low storage. Free space before starting a batch.");
            var marker=Path.Combine(Home,"last-version.txt");
            bool updated=!File.Exists(marker)||File.ReadAllText(marker)!="0.5.0";
            try{File.WriteAllText(marker,"0.5.0");}catch(IOException){}
            if(!hidden){if(Bool("first")||updated)DispatcherQueue.TryEnqueue(async ()=>{
                await System.Threading.Tasks.Task.Delay(reduced?0:480);
                if(!quitting&&!dialog&&AppWindow.IsVisible){if(Bool("first"))Accounts();else Changes();}
            });}
        }
        if(S("hold")=="")guardShown=false;
        if(S("hold")!=""&&!guardShown&&!dialog){
            guardShown=true;
            if(await Ask(S("hold"),Text("Downloads are paused. Continue for one hour?"),"Continue","Keep paused"))Send("continue");
        }
    }
    void StopEffects(){
        SetThreadExecutionState(0x80000000u);
        FinishEntrance();StopCounting();dismiss.Stop();railMotion.Stop();
        if(!smoke)Clipboard.ContentChanged-=ClipboardChanged;
    }
}
