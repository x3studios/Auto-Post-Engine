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
    readonly Grid rail=new(){Width=202,HorizontalAlignment=HorizontalAlignment.Left};
    readonly List<Button> entries=new();
    readonly DispatcherTimer motion=new(){Interval=TimeSpan.FromMilliseconds(16)};
    readonly DispatcherTimer dismiss=new(){Interval=TimeSpan.FromSeconds(7)};
    readonly Dictionary<string,double> counts=new();
    readonly Dictionary<string,(TextBlock label,int goal)> counters=new();
    TextBlock updateStatus=Text("",13);
    readonly TextBlock miniText=Text("",15,true);
    readonly ProgressBar miniProgress=new(){Minimum=0,Maximum=100};
    readonly Grid compact=new(){Padding=new Thickness(16),Visibility=Visibility.Collapsed};
    double goal=202;
    bool detached,mini,reduced,dialog,guardShown;
    ScrollViewer entering;
    string condition="",lastClipboard="";
    TranslateTransform translate;
    [DllImport("kernel32.dll")] static extern uint SetThreadExecutionState(uint flags);
    bool Advanced=>data["options"]["advanced"].GetValue<bool>();
    bool Option(string key)=>data["options"][key].GetValue<bool>();
    void BuildChrome(Grid body){
        reduced=!new Windows.UI.ViewManagement.UISettings().AnimationsEnabled;
        var top=new Grid{Height=48,Padding=new Thickness(12,0,155,0),ColumnSpacing=10};
        var title=Row(new Image{Source=new BitmapImage(new Uri(Path.Combine(Home,"icon.png"))),Width=24,Height=24},Text("Auto Post Engine",14,true));
        var find=new AutoSuggestBox{PlaceholderText="Search pages and help",QueryIcon=new SymbolIcon(Symbol.Find),Width=245,VerticalAlignment=VerticalAlignment.Center};
        string[] search=names.Concat(new[]{"Accounts","Help","What’s new","Mini mode"}).ToArray();
        find.TextChanged+=(_,e)=>{if(e.Reason==AutoSuggestionBoxTextChangeReason.UserInput)
            find.ItemsSource=search.Where(x=>x.Contains(find.Text,StringComparison.OrdinalIgnoreCase)).ToArray();};
        find.QuerySubmitted+=(_,e)=>{
            if(data==null)return;
            var query=e.ChosenSuggestion?.ToString()??e.QueryText;
            int idx=Array.FindIndex(names,x=>x.Equals(query,StringComparison.OrdinalIgnoreCase));
            if(idx>=0)Go(idx);else if(query=="Accounts")Accounts();else if(query=="Mini mode")Mini();
            else if(query=="What’s new")Changes();else Help(query=="Help"?"":query);
            find.Text="";
        };
        var controls=Row(find,Btn("Mini",Mini),Btn("Help",()=>Help("")));
        top.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(1,GridUnitType.Star)});
        top.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
        top.Children.Add(title);Grid.SetColumn(controls,1);top.Children.Add(controls);
        var frame=new Grid();
        frame.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        frame.RowDefinitions.Add(new RowDefinition());
        frame.Children.Add(top);
        var split=Split(rail,body);
        split.ColumnSpacing=0;split.ColumnDefinitions[0].Width=GridLength.Auto;
        Grid.SetRow(split,1);frame.Children.Add(split);
        var list=Column();list.Spacing=5;list.Margin=new Thickness(8,12,8,0);
        rail.Children.Add(list);
        void Entry(string icon,string text,Action click){
            var button=Btn("",click);
            button.HorizontalAlignment=HorizontalAlignment.Stretch;button.HorizontalContentAlignment=HorizontalAlignment.Left;
            button.Padding=new Thickness(10,10,0,10);
            var caption=Text(text);caption.TextWrapping=TextWrapping.NoWrap;
            var row=Row(new FontIcon{Glyph=icon,Width=20,FontSize=17},caption);row.Spacing=16;
            button.Content=row;
            ToolTipService.SetToolTip(button,new ToolTip{Content=text,Placement=PlacementMode.Right});
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(button,text);
            list.Children.Add(button);entries.Add(button);
        }
        Entry("\uE700","Navigation",()=>{goal=goal>100?58:202;motion.Start();});
        for(int i=0;i<names.Length;i++){int index=i;Entry(icons[i],names[i],()=>Go(index));}
        Entry("\uE77B","Accounts",()=>{if(data!=null) Accounts();});
        frame.SizeChanged+=(_,e)=>{if(e.NewSize.Width<910 && goal>100){goal=58;motion.Start();}};
        compact.Children.Add(Column(miniText,miniProgress,Row(Btn("Pause / resume",()=>Send("pause")),Btn("Full window",Mini))));
        nav.Children.Add(frame);nav.Children.Add(compact);
        Content=nav;
        if(AppWindowTitleBar.IsCustomizationSupported()){
            ExtendsContentIntoTitleBar=true;SetTitleBar(title);
            AppWindow.TitleBar.ButtonBackgroundColor=Microsoft.UI.Colors.Transparent;
            AppWindow.TitleBar.ButtonInactiveBackgroundColor=Microsoft.UI.Colors.Transparent;
        }
        frame.SizeChanged+=(_,e)=>{
            find.Width=e.NewSize.Width<800?150:245;
            controls.Visibility=e.NewSize.Width<600?Visibility.Collapsed:Visibility.Visible;
        };
        motion.Tick+=(_,_)=>Step();
        dismiss.Tick+=(_,_)=>{dismiss.Stop();info.IsOpen=false;};
        if(File.Exists(Path.Combine(Home,"accent.txt")))ApplyAccent(File.ReadAllText(Path.Combine(Home,"accent.txt")));
        Go(0);
        if(!smoke)Clipboard.ContentChanged+=ClipboardChanged;
    }
    void Go(int i){
        page=names[i];
        for(int n=0;n<entries.Count;n++){
            var b=entries[n];
            b.Style=StyleFor(n==i+1?"AccentButtonStyle":"DefaultButtonStyle");
            b.Opacity=n==i+1?1:.87;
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
    void Mini(){
        if(data==null)return;
        mini=!mini;
        nav.Children[0].Visibility=mini?Visibility.Collapsed:Visibility.Visible;
        compact.Visibility=mini?Visibility.Visible:Visibility.Collapsed;
        if(AppWindow.Presenter is OverlappedPresenter p){p.Restore();p.IsAlwaysOnTop=mini;}
        if(AppWindowTitleBar.IsCustomizationSupported()){
            ExtendsContentIntoTitleBar=!mini;
            if(!mini)SetTitleBar((UIElement)((Grid)((Grid)nav.Children[0]).Children[0]).Children[0]);
        }
        AppWindow.Resize(mini?new SizeInt32(490,245):new SizeInt32(1160,820));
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
        miniText.Text=Short(S("status"));miniProgress.Value=int.TryParse(S("percent").TrimEnd('%'),out int n)?n:0;
        SetThreadExecutionState(Bool("busy")&&Option("awake")?0x80000001u:0x80000000u);
        TaskProgress(Bool("busy"),n);
        if(old!=null && data["free"].GetValue<double>()<Math.Max(2,data["forecast"].GetValue<double>()) &&
             old["free"].GetValue<double>()>=Math.Max(2,old["forecast"].GetValue<double>()))
            Notice("Low storage. Free space before starting a batch.");
        if(old==null){
            CheckConditions();
            if(data["free"].GetValue<double>()<Math.Max(2,data["forecast"].GetValue<double>()))Notice("Low storage. Free space before starting a batch.");
            var marker=Path.Combine(Home,"last-version.txt");
            bool updated=!File.Exists(marker)||File.ReadAllText(marker)!="0.3.5";
            try{File.WriteAllText(marker,"0.3.5");}catch(IOException){}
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
