using System;
using System.Linq;
using System.IO;
using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.ApplicationModel.DataTransfer;

namespace Studio;

internal sealed partial class Shell
{
    static Style StyleFor(string name)=>(Style)Application.Current.Resources[name];
    static TextBlock Text(string value,double size=14,bool strong=false){
        var label=new TextBlock{Text=value,FontSize=size,TextWrapping=TextWrapping.Wrap,
            VerticalAlignment=VerticalAlignment.Center,Opacity=size<14?.76:1};
        if(strong)label.FontWeight=Microsoft.UI.Text.FontWeights.SemiBold;
        return label;
    }
    static TextBlock Accent(string value,double size=14){
        var label=Text(value,size);label.Style=StyleFor("Emphasis");return label;
    }
    static Border Tile(UIElement content)=>new(){Child=content,Style=StyleFor("Tile")};
    static StackPanel Column(params UIElement[] items){
        var c=new StackPanel{Spacing=9};foreach(var item in items)c.Children.Add(item);return c;
    }
    static StackPanel Row(params UIElement[] items){
        var row=Column(items);row.Orientation=Orientation.Horizontal;return row;
    }
    static Grid Split(params FrameworkElement[] items){
        var grid=new Grid{ColumnSpacing=12};
        foreach(var item in items){
            Grid.SetColumn(item,grid.ColumnDefinitions.Count);
            grid.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(1,GridUnitType.Star)});
            grid.Children.Add(item);
        }
        return grid;
    }
    static Button Btn(string text,Action click,bool primary=false){
        var b=new Button{Content=text,VerticalAlignment=VerticalAlignment.Bottom};
        if(primary)b.Style=StyleFor("AccentButtonStyle");
        b.Click+=(_,_)=>click();return b;
    }
    static ComboBox Pick(string title,string selected,params string[] choices){
        var c=new ComboBox{Header=title,HorizontalAlignment=HorizontalAlignment.Stretch};
        foreach(var choice in choices)c.Items.Add(choice);
        c.SelectedIndex=Math.Max(0,Array.FindIndex(choices,v=>v.Equals(selected,StringComparison.OrdinalIgnoreCase)));
        return c;
    }
    static string Value(ComboBox c)=>c.SelectedItem.ToString().ToLowerInvariant();
    ComboBox Profile()=>Pick("Account slot",S("profile"),"Default","2","3","4","5");
    ComboBox VisibilityPick()=>Pick("YouTube visibility",S("visibility"),"Private","Unlisted","Public");
    static string Label(string value)=>value switch{
        "youtube"=>"YouTube","tiktok"=>"TikTok","both"=>"YouTube + TikTok","none"=>"Process only",_=>value};
    static string Short(string v)=>v.Length>76?v.Substring(0,73)+"…":v;
    static Border Metric(string title,string value,string glyph)=>Tile(Column(
        Row(new FontIcon{Glyph=glyph,FontSize=15},Text(title,13)),Accent(value,28)));
    void Go(int i)=>nav.SelectedItem=nav.MenuItems[i];
    void Dashboard(StackPanel panel){
        var due=Items("jobs").Where(j=>j["state"].ToString()=="Pending").ToList();
        var action=Column(Accent(DateTime.Now.ToString("dddd, d MMMM")),
            Text(Bool("busy")?"Batch in progress":"What’s next?",23,true),
            Row(Btn(Bool("busy")?"View queue":"Add videos",()=>Go(1),true),
                Btn("Plan a post",()=>Go(3)),Btn("Account setup",()=>Send("setup"))));
        panel.Children.Add(Tile(action));
        panel.Children.Add(Split(Metric("Posted videos",S("posted"),"\uE73E"),
            Metric("Failed batches",S("failed"),"\uE7BA"),Metric("In queue",Items("queue").Count.ToString(),"\uE8FD"),
            Metric("Scheduled",due.Count.ToString(),"\uE787")));
        var next=Column(Text("Upcoming uploads",18,true));
        foreach(var j in due.Take(3)){
            next.Children.Add(Accent(j["due"].ToString()[..16]+"    "+Label(j["target"].ToString())));
            next.Children.Add(Text(Short(j["source"].ToString()),13));
        }
        if(!due.Any())next.Children.Add(Text("No upcoming posts. Choose a date in Calendar.",13));
        foreach(var f in Items("feeds").Where(f=>f["enabled"].GetValue<bool>()).OrderBy(f=>f["due"].ToString()).Take(2))
            next.Children.Add(Text("Channel check   "+f["due"]+"   "+Short(f["url"].ToString()),13));
        var accounts=Column(Text("Connected accounts",18,true),Text("Last verified in the browser",13));
        foreach(var kv in data["accounts"].AsObject())
            accounts.Children.Add(Column(Accent(kv.Key),Text(kv.Value.ToString(),13)));
        if(data["accounts"].AsObject().Count==0)accounts.Children.Add(Text("No verified sign-ins yet."));
        accounts.Children.Add(Btn("Verify accounts",()=>Send("setup")));
        panel.Children.Add(Split(Tile(next),Tile(accounts)));
        var recent=Column(Text("Recent activity",18,true));
        foreach(var e in Items("events").Take(3))recent.Children.Add(Text(e[0]+"   ·   "+e[1]+"   ·   "+e[2]));
        foreach(var v in Items("history").Take(3))recent.Children.Add(Text(v[2]+"   ·   "+v[4]+"   "+v[6]+"   ·   "+v[1]));
        if(recent.Children.Count==1)recent.Children.Add(Text("Completed videos and failed tasks will appear here.",13));
        foreach(var j in Items("jobs").Where(j=>j["state"].ToString()=="Review").Take(3))
            recent.Children.Add(Accent("Needs review   ·   "+j["source"]));
        panel.Children.Add(Tile(recent));
    }
    string draft="";
    void QueuePage(StackPanel panel){
        var input=new TextBox{PlaceholderText="Paste a video link",Text=draft};
        input.TextChanged+=(_,_)=>draft=input.Text;
        var profile=Profile();var visibility=VisibilityPick();
        var destination=Pick("Destination",Label(S("target")),"Process only","YouTube","TikTok","YouTube + TikTok");
        var options=Split(destination,profile,visibility);
        options.IsHitTestVisible=!Bool("busy");
        var actions=Bool("busy")?Row(Btn(Bool("paused")?"Resume":"Pause",()=>Send("pause"),true),
            Btn("Stop",()=>Send("stop")),Btn("View activity",()=>Send("tools","0"))):
            Row(Btn("Start batch",()=>Send("run",new[]{"none","youtube","tiktok","both"}[destination.SelectedIndex],
                new{profile=Value(profile),visibility=Value(visibility)}),true),
                Btn("Video & post options",()=>Send("tools","0")));
        panel.Children.Add(Tile(Column(input,Row(Btn("Add link",()=>{Send("add",input.Text);input.Text="";}),
            Btn("Choose files…",()=>Send("files"))),options,actions)));
        panel.Children.Add(Text("Videos   ·   "+Items("queue").Count,18,true));
        foreach(var v in Items("queue")){
            string src=v.ToString();
            string image=data["images"][src]?.ToString();
            var preview=new Grid{Height=76,Width=135,HorizontalAlignment=HorizontalAlignment.Left};
            preview.Children.Add(new FontIcon{Glyph="\uE714"});
            if(Uri.TryCreate(image,UriKind.Absolute,out var uri))
                preview.Children.Add(new Image{Source=new BitmapImage(uri){DecodePixelWidth=320},Stretch=Stretch.Uniform});
            var buttons=Row(Btn("Preview",()=>Send("preview",src)),Btn("Schedule",()=>{calendarSource=src;Go(3);}),
                Btn("Remove",()=>Send("remove",src)));
            var line=Split(preview,Column(Text(Short(src)),buttons));
            line.ColumnDefinitions[0].Width=GridLength.Auto;
            var tile=Tile(line);
            var menu=new MenuFlyout();
            foreach(var pair in new[]{("Load thumbnail","preview"),("Move to top","top"),("Remove","remove")}){
                var item=new MenuFlyoutItem{Text=pair.Item1};
                item.Click+=(_,_)=>Send(pair.Item2,src);
                menu.Items.Add(item);
            }
            tile.ContextFlyout=menu;
            panel.Children.Add(tile);
        }
    }
    void Channels(StackPanel panel){
        var link=new TextBox{PlaceholderText="YouTube channel, Shorts tab or TikTok profile"};
        var mode=Pick("Choose video","Newest","Newest","Random");
        var interval=Pick("Check every (hours)","24","1","3","6","12","24","168");
        var target=Pick("Destination","YouTube","YouTube","TikTok");
        panel.Children.Add(Tile(Column(Text("Follow a channel",18,true),link,Split(mode,interval,target),
            Text("New videos go to the review inbox. Use advanced rules for automatic uploads.",13),
            Row(Btn("Follow",()=>Send("follow",link.Text,new{mode=Value(mode),hours=Value(interval),target=Value(target)}),true),
                Btn("Advanced rules",()=>Send("tools","3"))))));
        foreach(var f in Items("feeds")){
            string url=f["url"].ToString();bool enabled=f["enabled"].GetValue<bool>();
            panel.Children.Add(Tile(Column(Text(url,15,true),Text(Label(f["target"].ToString())+"   ·   "+f["mode"]+
                (enabled?"   ·   Next check "+f["due"]:"   ·   Paused")),Btn(enabled?"Pause":"Resume",()=>Send("toggle",url)))));
        }
        panel.Children.Add(Text("Review inbox",18,true));
        if(Items("pending").Count>0)panel.Children.Add(Tile(Column(Text(Items("pending")[0].ToString()),
            Row(Btn("Add to queue",()=>Send("accept")),Btn("Review all",()=>Send("tools","5"))))));
        else panel.Children.Add(Text("No videos waiting for review.",13));
    }
    void History(StackPanel panel){
        panel.Children.Add(Btn("Search or export history",()=>Send("tools","1")));
        foreach(var v in Items("events").Take(12))
            panel.Children.Add(Tile(Column(Accent(v[1].ToString()),Text(v[0]+"    "+v[2]))));
        foreach(var v in Items("history"))
            panel.Children.Add(Tile(Column(Text(v[1]?.ToString()??"",16,true),Text(v[2]+"   ·   "+v[4]+"   "+v[6],13))));
    }
    DateTime week=DateTime.Today;
    string calendarSource="";
    void CalendarPage(StackPanel panel){
        var source=new TextBox{Header="Video link or local file",Text=calendarSource};
        source.TextChanged+=(_,_)=>calendarSource=source.Text;
        var day=new CalendarDatePicker{Date=DateTimeOffset.Now.AddHours(1),Header="Date",MinDate=DateTimeOffset.Now.Date};
        var time=new TimePicker{Header="Local time",ClockIdentifier="24HourClock",Time=DateTime.Now.AddHours(1).TimeOfDay};
        var jitter=Pick("Random delay (minutes)","0","0","10","30","60","120","240");
        var target=Pick("Publish to","YouTube","YouTube","TikTok");
        var visibility=VisibilityPick();
        visibility.SelectedIndex=0;
        var profile=Profile();
        var add=Btn("Schedule post",()=>{
            if(day.Date==null || string.IsNullOrWhiteSpace(source.Text)){Notice("Choose a date and video.");return;}
            var when=day.Date.Value.Date.Add(time.Time);
            week=when.Date;
            Send("schedule",source.Text,new{target=Value(target),profile=Value(profile),visibility=Value(visibility),
                jitter=Value(jitter),when=when.ToString("yyyy-MM-ddTHH:mm",System.Globalization.CultureInfo.InvariantCulture)});
        },true);
        panel.Children.Add(Tile(Column(source,Split(day,time,jitter),Split(target,profile,visibility),
            Text("One whole video. A random delay adds up to the selected minutes. Keep the app running. Overdue posts wait for an available slot.",13),add)));
        panel.Children.Add(Row(Btn("Previous",()=>{week=week.AddDays(-7);Render(false);}),
            Btn("Today",()=>{week=DateTime.Today;Render(false);}),Btn("Next",()=>{week=week.AddDays(7);Render(false);}),
            Text(week.ToString("d MMM")+" – "+week.AddDays(6).ToString("d MMM yyyy"),17,true)));
        panel.Children.Add(Text($"Drag a pending post to another day to keep its time. Daily limits   ·   YouTube {S("youtube")}   ·   TikTok {S("tiktok")}",13));
        foreach(var date in Enumerable.Range(0,7).Select(i=>week.AddDays(i))){
            var key=date.ToString("yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture);
            var content=Column(date==DateTime.Today?Accent("Today   ·   "+date.ToString("ddd d MMM")):Text(date.ToString("ddd d MMM"),15,true));
            foreach(var job in Items("jobs").Where(j=>j["due"].ToString().StartsWith(key))){
                string id=job["id"].ToString(),state=job["state"].ToString();
                var item=Column(Text(job["due"].ToString().Substring(11,5)+"    "+Label(job["target"].ToString())+
                    "    ·    "+job["profile"]+"    ·    "+state,14,true),Text(Short(job["source"].ToString()),13));
                if(state=="Pending"){
                    item.CanDrag=true;
                    item.DragStarting+=(_,e)=>{e.Data.SetText("job:"+id);e.Data.RequestedOperation=DataPackageOperation.Move;};
                }
                if(state=="Pending" || state=="Review"){
                    var row=Split(item,Btn(state=="Review"?"Dismiss":"Cancel post",()=>Send("cancel",id)));
                    row.ColumnDefinitions[1].Width=GridLength.Auto;
                    content.Children.Add(row);
                }else content.Children.Add(item);
            }
            var tile=Tile(content);
            tile.AllowDrop=true;
            tile.DragOver+=(_,e)=>{if(e.DataView.Contains(StandardDataFormats.Text))e.AcceptedOperation=DataPackageOperation.Move;};
            tile.Drop+=async (_,e)=>{
                if(!e.DataView.Contains(StandardDataFormats.Text))return;
                string token=await e.DataView.GetTextAsync();
                if(token.StartsWith("job:") && int.TryParse(token[4..],out int id))
                    Send("move",id.ToString(),new{day=key});
            };
            panel.Children.Add(tile);
        }
    }
    void Analytics(StackPanel panel){
        panel.Children.Add(Split(Metric("Posted videos",S("posted"),"\uE73E"),Metric("Failed batches",S("failed"),"\uE7BA")));
        var links=new TextBox{Header="Published video links · one per line",AcceptsReturn=true,MinHeight=84,Text=S("links")};
        panel.Children.Add(Tile(Column(Text("Platform metrics",18,true),links,
            Text("Requires APE_YOUTUBE_API_KEY or APE_TIKTOK_TOKEN (video.list). Browser sign-ins are separate. Missing figures are shown as —.",13),
            Btn("Refresh metrics",()=>Send("analytics",links.Text),true))));
        if(Items("metrics").Count==0)return;
        panel.Children.Add(Text("Highest average views by posting hour",18,true));
        foreach(var line in Items("highlights"))panel.Children.Add(Accent(line.ToString()));
        panel.Children.Add(Text("Local publication times   ·   Lifetime totals   ·   Last refreshed "+S("refreshed"),13));
        foreach(var r in Items("metrics")){
            string Count(int i)=>r[i]?.ToString()??"—";
            panel.Children.Add(Tile(Column(Text(r[0]+"   ·   "+r[1],16,true),Text(r[2].ToString(),13),
                Split(Text(Count(3)+" views"),Text(Count(4)+" likes"),Text(Count(5)+" comments")))));
        }
    }
    void Settings(StackPanel panel){
        var theme=Pick("Appearance",nav.RequestedTheme==ElementTheme.Default?"System":nav.RequestedTheme.ToString(),"System","Light","Dark");
        theme.SelectionChanged+=(_,_)=>{
            nav.RequestedTheme=new[]{ElementTheme.Default,ElementTheme.Light,ElementTheme.Dark}[theme.SelectedIndex];
            try{File.WriteAllText(themePath,nav.RequestedTheme.ToString());}catch(Exception){Notice("Could not save appearance.");}
        };
        panel.Children.Add(Tile(Column(Text("Personalisation",18,true),theme,Text("Uses your Windows accent colour and Mica where available.",13))));
        ToggleSwitch Toggle(string title,string key)=>new(){Header=title,IsOn=Bool(key)};
        var tray=Toggle("Close to system tray","tray");var notify=Toggle("Batch notifications","notify");
        var updates=Toggle("Automatic update checks","update");
        NumberBox Limit(string name,string key)=>new(){Header=name,Minimum=1,Maximum=100,Value=int.Parse(S(key)),SpinButtonPlacementMode=NumberBoxSpinButtonPlacementMode.Inline};
        var yt=Limit("YouTube","youtube");var tt=Limit("TikTok","tiktok");
        panel.Children.Add(Tile(Column(Text("Calendar limits",18,true),Text("Maximum daily attempts per destination, including jobs held for review. Manual batches and channel rules are separate.",13),
            Split(yt,tt),Split(tray,notify,updates),Btn("Save preferences",()=>{
                if(!double.IsFinite(yt.Value)||!double.IsFinite(tt.Value)){Notice("Enter a daily limit.");return;}
                Send("settings","",new{youtube=(int)yt.Value,tiktok=(int)tt.Value,tray=tray.IsOn,notify=notify.IsOn,update=updates.IsOn});
            },true))));
        panel.Children.Add(Tile(Column(Text("Auto Post Engine   ·   0.1.0",17,true),
            Row(Btn("Account setup",()=>Send("setup")),Btn("Check for updates",()=>Send("update")),
                Btn("Advanced settings",()=>Send("tools","2"))),
            Btn("Exit app",()=>{if(!Bool("busy"))Quit();else Notice("Stop the batch before exiting.");}))));
    }
}
