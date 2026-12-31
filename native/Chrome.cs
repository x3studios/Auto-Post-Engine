using System;
using System.Linq;
using System.IO;
using System.Diagnostics;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Runtime.InteropServices;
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
    readonly AutoSuggestBox find=new(){PlaceholderText="Search pages and help",VerticalAlignment=VerticalAlignment.Center,Visibility=Visibility.Collapsed};
    Button searchButton,miniButton,helpButton,pauseMini;
    SizeInt32 savedSize;
    bool maximized;
    readonly TextBlock miniHeading=Text("Ready",16,true),miniPct=Accent("",15),miniEta=Text("",12);
    readonly Grid rail=new(){Width=224,HorizontalAlignment=HorizontalAlignment.Left};
    readonly List<Button> entries=new();
    readonly DispatcherTimer motion=new(){Interval=TimeSpan.FromMilliseconds(16)};
    readonly DispatcherTimer dismiss=new(){Interval=TimeSpan.FromSeconds(7)};
    readonly Dictionary<string,double> counts=new();
    readonly Dictionary<string,(TextBlock label,int goal)> counters=new();
    TextBlock updateStatus=Text("",13);
    readonly TextBlock miniText=Text("",15,true);
    readonly ProgressBar miniProgress=new(){Minimum=0,Maximum=100};
    readonly Grid compact=new(){Padding=new Thickness(16),Visibility=Visibility.Collapsed};
    double goal=224;
    bool detached,mini,reduced,dialog,guardShown;
    ScrollViewer entering;
    string condition="",lastClipboard="";
    TranslateTransform translate;
    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint flags);
    bool Advanced=>data["options"]["advanced"].GetValue<bool>();
    bool Option(string key)=>data["options"][key].GetValue<bool>();
    void BuildChrome(Grid body){
        reduced=!new Windows.UI.ViewManagement.UISettings().AnimationsEnabled;
        searchButton=WindowFrame.IconButton("\uE721","Search",()=>Search(find.Visibility!=Visibility.Visible));
        miniButton=WindowFrame.IconButton("\uE8A7","Mini mode",Mini);
        helpButton=WindowFrame.IconButton("\uE897","Help",()=>Help(""));
        foreach(var element in new UIElement[]{find,searchButton,miniButton,helpButton})chrome.Commands.Children.Add(element);
        find.KeyDown+=(_,e)=>{
            if(e.Key==Windows.System.VirtualKey.Escape){Search(false);searchButton.Focus(FocusState.Keyboard);e.Handled=true;}
        };
        find.LostFocus+=(_,_)=>DispatcherQueue.TryEnqueue(()=>{
            if(find.FocusState==FocusState.Unfocused && !find.IsSuggestionListOpen &&
               searchButton.FocusState==FocusState.Unfocused)Search(false);
        });
        string[] search=names.Concat(new[]{"Accounts","Help","What’s new","Mini mode"}).ToArray();
        find.TextChanged+=(_,e)=>{if(e.Reason==AutoSuggestionBoxTextChangeReason.UserInput)
            find.ItemsSource=search.Where(x=>x.Contains(find.Text,StringComparison.OrdinalIgnoreCase)).ToArray();};
        find.QuerySubmitted+=(_,e)=>{
            if(data==null)return;
            var query=e.ChosenSuggestion?.ToString()??e.QueryText;
            int idx=Array.FindIndex(names,x=>x.Equals(query,StringComparison.OrdinalIgnoreCase));
            if(idx>=0)Go(idx);else if(query=="Accounts")Accounts();else if(query=="Mini mode")Mini();
            else if(query=="What’s new")Changes();else Help(query=="Help"?"":query);
            Search(false);
        };
        var split=Split(rail,body);
        split.ColumnSpacing=0;split.ColumnDefinitions[0].Width=GridLength.Auto;
        var list=Column();list.Spacing=4;list.Margin=new Thickness(8,8,8,10);
        rail.Children.Add(new ScrollViewer{Content=list,HorizontalScrollMode=ScrollMode.Disabled,
            HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled});
        void Entry(string icon,string text,Action click){
            var button=Btn("",click);
            button.HorizontalAlignment=HorizontalAlignment.Stretch;button.HorizontalContentAlignment=HorizontalAlignment.Left;
            button.Padding=new Thickness(11,0,0,0);button.Height=40;button.Style=StyleFor("ChromeButton");
            var caption=Text(text);caption.TextWrapping=TextWrapping.NoWrap;
            var row=Row(new FontIcon{Glyph=icon,Width=20,FontSize=16},caption);row.Spacing=13;
            button.Content=row;
            ToolTipService.SetToolTip(button,new ToolTip{Content=text,Placement=PlacementMode.Right});
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(button,text);
            var indicator=new Border{Style=StyleFor("Indicator"),Width=3,Height=18,IsHitTestVisible=false,
                HorizontalAlignment=HorizontalAlignment.Left,VerticalAlignment=VerticalAlignment.Center,Visibility=Visibility.Collapsed};
            var item=new Grid();item.Children.Add(button);item.Children.Add(indicator);
            list.Children.Add(item);entries.Add(button);indicators.Add(indicator);
        }
        Entry("\uE700","Navigation",()=>{goal=goal>100?58:224;motion.Start();});
        for(int i=0;i<names.Length;i++){int index=i;Entry(icons[i],names[i],()=>Go(index));}
        Entry("\uE77B","Accounts",()=>{if(data!=null) Accounts();});
        nav.Children.Add(split);nav.Children.Add(compact);
        nav.SizeChanged+=(_,e)=>{
            if(!mini && e.NewSize.Width<910 && goal>100){goal=58;motion.Start();}
            find.Width=Math.Clamp(e.NewSize.Width-410,120,276);
        };
        BuildMini();
        motion.Tick+=(_,_)=>Step();
        dismiss.Tick+=(_,_)=>{dismiss.Stop();info.IsOpen=false;};
        if(File.Exists(Path.Combine(Home,"accent.txt")))ApplyAccent(File.ReadAllText(Path.Combine(Home,"accent.txt")));
        Go(0);
        if(!smoke)Clipboard.ContentChanged+=ClipboardChanged;
    }
    void Search(bool open){
        if(!open){find.IsSuggestionListOpen=false;find.Text="";}
        find.Visibility=open?Visibility.Visible:Visibility.Collapsed;
        ((FontIcon)searchButton.Content).Glyph=open?"\uE711":"\uE721";
        string name=open?"Close search":"Search";
        ToolTipService.SetToolTip(searchButton,name);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(searchButton,name);
        if(open)find.Focus(FocusState.Programmatic);
    }
    void Go(int i){
        page=names[i];
        for(int n=0;n<entries.Count;n++){
            bool selected=n==i+1;
            entries[n].Style=StyleFor(selected?"SelectedEntry":"ChromeButton");
            indicators[n].Visibility=selected?Visibility.Visible:Visibility.Collapsed;
        }
        if(data!=null)Render(true);
    }
    void Animate(ScrollViewer viewer,bool enabled){

        entering=null;
        if(enabled && !reduced){
            translate=new TranslateTransform{Y=12};viewer.RenderTransform=translate;
            entering=viewer;viewer.Opacity=.45;
        }
        motion.Start();
    }
    void Step(){
        bool more=false;
        double Slide(double from,double to){
            if(reduced||Math.Abs(to-from)<.3)return to;
            more=true;return from+(to-from)*.27;
        }
        rail.Width=Slide(rail.Width,goal);
        foreach(var b in entries){
            var caption=((StackPanel)b.Content).Children[1];
            caption.Visibility=rail.Width<165?Visibility.Collapsed:Visibility.Visible;
        }
        if(entering!=null){
            translate.Y=Slide(translate.Y,0);entering.Opacity=1-translate.Y/22;
            if(translate.Y==0)entering=null;
        }
        foreach(var (key,item) in counters){
            counts[key]=Slide(counts.GetValueOrDefault(key),item.goal);
            item.label.Text=Math.Round(counts[key]).ToString("N0");
        }
        if(!more)motion.Stop();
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
        ((FontIcon)pauseMini.Content).Glyph=paused?"\uE768":"\uE769";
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
        searchButton.Visibility=helpButton.Visibility=mini?Visibility.Collapsed:Visibility.Visible;
        ((FontIcon)miniButton.Content).Glyph=mini?"\uE740":"\uE8A7";
        string label=mini?"Full window":"Mini mode";
        ToolTipService.SetToolTip(miniButton,label);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(miniButton,label);
        if(p!=null){p.IsAlwaysOnTop=mini;p.IsMaximizable=!mini;p.IsResizable=!mini;}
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
        if(info.Severity==InfoBarSeverity.Success && !reduced)
            info.Transitions=new Microsoft.UI.Xaml.Media.Animation.TransitionCollection{new Microsoft.UI.Xaml.Media.Animation.EntranceThemeTransition()};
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
        updateStatus.Text=S("updateText");
        RefreshMini();
        int n=(int)miniProgress.Value;
        if(liveProgress!=null){
            if(liveProgress.Value!=n)liveProgress.Value=n;
            if(liveMessage.Text!=S("status"))liveMessage.Text=S("status");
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
            bool updated=!File.Exists(marker)||File.ReadAllText(marker)!="0.3.6";
            try{File.WriteAllText(marker,"0.3.6");}catch(IOException){}
            if(!hidden){if(Bool("first"))Accounts();else if(updated)Changes();}
        }
        if(S("hold")=="")guardShown=false;
        if(S("hold")!=""&&!guardShown&&!dialog){
            guardShown=true;
            if(await Ask(S("hold"),Text("Downloads are paused. Continue for one hour?"),"Continue","Keep paused"))Send("continue");
        }
    }
    void StopEffects(){
        SetThreadExecutionState(0x80000000u);
        motion.Stop();dismiss.Stop();
        if(!smoke)Clipboard.ContentChanged-=ClipboardChanged;
    }
}
