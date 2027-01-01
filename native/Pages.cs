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
        var label=new TextBlock{FontFamily=new FontFamily("Segoe UI Variable Text, Segoe UI"),Text=value,FontSize=size,TextWrapping=TextWrapping.Wrap,
            VerticalAlignment=VerticalAlignment.Center,Opacity=size<14?.76:1};
        if(strong)label.FontWeight=Microsoft.UI.Text.FontWeights.SemiBold;
        return label;
    }
    static TextBlock Accent(string value,double size=14){
        var label=Text(value,size);label.Style=StyleFor("Emphasis");return label;
    }
    static Border Tile(UIElement content)=>new(){Child=content,Style=StyleFor("Tile")};
    static StackPanel Column(params UIElement[] items){
        var c=new StackPanel{Spacing=8};foreach(var item in items)c.Children.Add(item);return c;
    }
    static StackPanel Row(params UIElement[] items){
        var row=Column(items);row.Orientation=Orientation.Horizontal;return row;
    }
    static Grid Split(params FrameworkElement[] items){
        var grid=new Grid{ColumnSpacing=16};
        foreach(var item in items){
            Grid.SetColumn(item,grid.ColumnDefinitions.Count);
            grid.ColumnDefinitions.Add(new ColumnDefinition{Width=new GridLength(1,GridUnitType.Star)});
            grid.Children.Add(item);
        }
        return grid;
    }
    static Button Btn(string text,Action click,bool primary=false){
        var b=new Button{Content=text,Padding=new Thickness(10,4,10,4),HorizontalAlignment=HorizontalAlignment.Left,MinWidth=44,MinHeight=32,CornerRadius=new CornerRadius(4),VerticalAlignment=VerticalAlignment.Bottom};
        if(primary)b.Style=StyleFor("AccentButtonStyle");
        b.Click+=(_,_)=>click();return b;
    }
    static ComboBox Pick(string title,string selected,params string[] choices){
        var c=new ComboBox{MinHeight=44,Header=title,HorizontalAlignment=HorizontalAlignment.Stretch};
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
    Grid Metric(string title,string value,string glyph){
        var number=Text(value,15,true);
        Microsoft.UI.Xaml.Documents.Typography.SetNumeralAlignment(number,FontNumeralAlignment.Tabular);
        if(int.TryParse(value,out int goal))counters[title]=(number,goal);
        var line=Split(new Outline(glyph),Text(title),number);
        line.ColumnDefinitions[0].Width=line.ColumnDefinitions[2].Width=GridLength.Auto;
        line.MinHeight=40;
        return line;
    }
    static Border DashboardCard(params UIElement[] items){
        var content=Column(items);content.Spacing=12;
        var card=Tile(content);card.Padding=new Thickness(24,20,24,20);
        return card;
    }
    static Grid DashboardPair(FrameworkElement first,FrameworkElement second){
        var pair=Split(first,second);
        pair.ColumnSpacing=pair.RowSpacing=8;
        pair.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        pair.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        pair.SizeChanged+=(_,e)=>{
            bool single=e.NewSize.Width<800;
            if((Grid.GetRow(second)==1)==single)return;
            pair.ColumnDefinitions[1].Width=single?new GridLength(0):new GridLength(1,GridUnitType.Star);
            Grid.SetColumn(second,single?0:1);Grid.SetRow(second,single?1:0);
            Grid.SetColumnSpan(first,single?2:1);Grid.SetColumnSpan(second,single?2:1);
        };
        return pair;
    }
    TextBlock liveMessage;
    ProgressBar liveProgress;
    void Dashboard(StackPanel panel){
        var due=Items("jobs").Where(j=>j["state"].ToString()=="Pending").ToList();
        var cards=new System.Collections.Generic.Dictionary<string,FrameworkElement>();
        var logo=new Image{Width=88,Height=88,Source=new BitmapImage(new Uri(Path.Combine(Home,"icon.png")))};
        var summary=Column(Text("Auto Post Engine",16,true),Text(Label(S("target")),13));
        summary.VerticalAlignment=VerticalAlignment.Center;summary.Spacing=4;
        var actions=Row(Btn(Bool("busy")?"View queue":"Add videos",()=>Go(1),true),Btn("Plan a post",()=>Go(3)));
        actions.VerticalAlignment=VerticalAlignment.Center;
        var intro=Split(logo,summary,actions);
        intro.ColumnDefinitions[0].Width=intro.ColumnDefinitions[2].Width=GridLength.Auto;
        intro.Margin=new Thickness(0,8,0,16);
        panel.Children.Add(intro);
        var shortcuts=Row(Btn("Customise",Arrange));
        int resume=Array.IndexOf(names,Pref("last"));
        if(resume>0)shortcuts.Children.Add(Btn("Continue in "+names[resume],()=>Go(resume)));
        if(Bool("busy")){
            liveMessage=Text(LiveText());liveMessage.MaxLines=2;
            liveProgress=new ProgressBar{Maximum=100,Value=miniProgress.Value};
            var live=Column(liveMessage,liveProgress,Btn(Bool("paused")?"Resume":"Pause",()=>Send("pause")));
            var hero=Split(Preview(S("active"),180),live);hero.ColumnDefinitions[0].Width=GridLength.Auto;
            panel.Children.Add(Tile(hero));
        }
        cards["Overview"]=DashboardCard(Text("Publishing overview",20,true),Metric("Posted videos",S("posted"),"\uE73E"),
            Metric("Failed batches",S("failed"),"\uE7BA"),Metric("In queue",Items("queue").Count.ToString(),"\uE8FD"),
            Metric("Scheduled",due.Count.ToString(),"\uE787"));
        var next=Column(Text("Upcoming uploads",20,true));
        foreach(var j in due.Take(3)){
            next.Children.Add(Accent(j["due"].ToString()[..16]+"    "+Label(j["target"].ToString())));
            next.Children.Add(Text(Short(j["source"].ToString()),13));
        }
        if(!due.Any())next.Children.Add(Text("No upcoming posts. Choose a date in Calendar.",13));
        foreach(var f in Items("feeds").Where(f=>f["enabled"].GetValue<bool>()).OrderBy(f=>f["due"].ToString()).Take(2))
            next.Children.Add(Text("Channel check   "+f["due"]+"   "+Short(f["url"].ToString()),13));
        var accounts=Column(Text("Connected accounts",16,true));
        foreach(var kv in data["accounts"].AsObject())
        {
            string slot=kv.Key.Split('·').ElementAtOrDefault(1)?.Trim()??"default" ;
            var portrait=Portrait(kv.Key);
            bool active=slot==S("profile")&&kv.Key.Split('·').Last().Trim()==S("browser");
            var use=Btn(active?"Selected":"Use slot",()=>Send("queuePrefs","",new{profile=slot,browser=kv.Key.Split('·').Last().Trim()}));
            use.IsEnabled=!Bool("busy")&&!active;
            var account=Split(portrait,Column(Text(UserName(kv.Key),14,true),Text(kv.Key+" · Verified "+kv.Value,13)),use);
            account.ColumnDefinitions[0].Width=account.ColumnDefinitions[2].Width=GridLength.Auto;
            accounts.Children.Add(account);
        }
        if(data["accounts"].AsObject().Count==0)accounts.Children.Add(Text("No verified sign-ins yet."));
        accounts.Children.Add(Btn("Manage accounts",Accounts));
        cards["Coming up"]=DashboardCard(next,accounts);
        var recent=Column(Text("Recent activity",20,true));
        foreach(var e in Items("events").Take(3))recent.Children.Add(Text(e[0]+"   ·   "+e[1]+"   ·   "+e[2]));
        foreach(var v in Items("history").Take(3))recent.Children.Add(Text(v[2]+"   ·   "+v[4]+"   "+v[6]+"   ·   "+v[1]));
        if(recent.Children.Count==1)recent.Children.Add(Empty("\uE9F9","Ready for your first video","Your processing and publishing results will appear here."));
        foreach(var j in Items("jobs").Where(j=>j["state"].ToString()=="Review").Take(3))
            recent.Children.Add(Accent("Needs review   ·   "+j["source"]));
        if(Items("holds").Count>0)recent.Children.Add(Btn("Review uncertain uploads in History",()=>Go(5)));
        cards["Activity"]=DashboardCard(recent);
        cards["This week"]=Week();
        cards["Storage"]=DashboardCard(Text("Local storage",20,true),Text($"{S("free")} GB free   ·   {S("forecast")} GB estimated for this queue   ·   {S("savings")} MB recoverable"),Btn("Manage storage",()=>RunCommand("Automation and recovery")));
        cards["Recent videos"]=RecentVideos();
        var visible=Order().Where(name=>!On("hide"+name)).Select(name=>cards[name]).ToArray();
        for(int n=0;n<visible.Length;n+=2){
            if(n+1==visible.Length)panel.Children.Add(visible[n]);
            else panel.Children.Add(DashboardPair(visible[n],visible[n+1]));
        }
        panel.Children.Add(shortcuts);
    }
    string draft="";
    void QueuePage(StackPanel panel){
        var input=new TextBox{PlaceholderText="Paste a video link",Text=draft};
        input.TextChanged+=(_,_)=>draft=input.Text;
        var destination=S("target");
        var options=Row(Text("Destination",13),Text(Label(destination),14,true),Btn("Accounts",Accounts));
        var actions=Bool("busy")?Row(Btn(Bool("paused")?"Resume":"Pause",()=>Send("pause"),true),
            Btn("Stop",()=>Send("stop")),Btn("View activity",async ()=>await Ask("Activity",Text(S("activity")),"","Close"))):
            Row(Btn("Start batch",()=>Send("run",destination,new{profile=S("profile")}),true),
                Btn("Video & post options",Video));
        panel.Children.Add(Tile(Column(input,Row(Btn("Add link",()=>{Send("add",input.Text);input.Text="";}),
            Btn("Choose files…",Files)),options,actions)));
        downloads=Column();ShowTransfers();panel.Children.Add(downloads);
        panel.Children.Add(Text("Videos   ·   "+Items("queue").Count,18,true));
        MediaList(panel);
    }
    void Channels(StackPanel panel){
        var link=localSearch=new TextBox{PlaceholderText="YouTube channel, Shorts tab or TikTok profile"};
        var mode=Pick("Choose video","Newest","Newest","Random");
        var interval=Pick("Check every (hours)","24","1","3","6","12","24","168");
        var target=Pick("Destination","YouTube","YouTube","TikTok");
        panel.Children.Add(Tile(Column(Text("Follow a channel",18,true),link,Split(mode,interval,target),
            Text("New videos go to the review inbox. Use advanced rules for automatic uploads.",13),
            Row(Btn("Follow",()=>Send("follow",link.Text,new{mode=Value(mode),hours=Value(interval),target=Value(target)}),true),
                Btn("How it works",()=>Help("Channels"))))));
        foreach(var f in Items("feeds")){
            string url=f["url"].ToString();bool enabled=f["enabled"].GetValue<bool>();
            var details=f["details"];
            var icon=new PersonPicture{Width=40,Height=40,DisplayName=details["name"]?.ToString()??url};
            if(Uri.TryCreate(details["avatar"]?.ToString(),UriKind.Absolute,out var avatar))icon.ProfilePicture=new BitmapImage(avatar);
            var actions=Row(Btn(enabled?"Pause":"Resume",()=>Send("toggle",url)),Btn("Rules",()=>Rule(f)),
                Btn("Unfollow",async ()=>{if(await Ask("Unfollow channel?",Text(url),"Unfollow"))Send("unfollow",url);}));
            var channel=Tile(Column(Row(icon,Text(Short(details["name"]?.ToString()??url)+(details["verified"]?.GetValue<bool>()==true?"  ·  Verified":""),15,true)),
                Text(Label(f["target"].ToString())+"   ·   "+f["mode"]+(enabled?"   ·   Next check "+f["due"]:"   ·   Paused")),actions));
            channel.ContextFlyout=Actions((enabled?"Pause":"Resume",()=>Send("toggle",url)),("Posting rules…",()=>Rule(f)),("Copy channel link",()=>Copy(url)));
            panel.Children.Add(channel);
        }
        if(Items("feeds").Count==0)panel.Children.Add(Empty("\uE768","Follow your first channel","Choose newest or random unseen videos."));
        panel.Children.Add(Text("Review inbox",18,true));
        if(Items("pending").Count>0)panel.Children.Add(Tile(Column(Text(Items("pending")[0].ToString()),
            Row(Btn("Add to queue",()=>Send("accept")),Btn("Dismiss first",()=>Send("dismiss"))))));
        else panel.Children.Add(Text("No videos waiting for review.",13));
    }
    void History(StackPanel panel){
        foreach(var attempt in Items("holds")){
            var row=attempt.AsArray();
            async void Resolve(bool posted){
                if(await Ask("Confirm upload status",Text(posted?"Keep this part blocked as already posted?":"Allow another attempt? Only continue if the post is absent from the destination."),"Confirm"))
                    Send("resolve","",new{attempt=row,posted});
            }
            panel.Children.Add(Tile(Column(Accent("Review before retrying"),Text(row[0]+"   ·   "+row[1]+"   ·   Account "+row[2]+"   ·   Part "+row[3]),
                Row(Btn("Already posted",()=>Resolve(true)),Btn("Not posted",()=>Resolve(false))))));
        }
        var filter=localSearch=Input("Search history");
        var results=Column();
        panel.Children.Add(Row(Btn("Export CSV",()=>Export(false,true)),Btn("Copy activity",()=>Copy(S("activity")))));
        panel.Children.Add(filter);
        panel.Children.Add(results);
        void Filter(){
        results.Children.Clear();
        foreach(var v in Items("events").Where(x=>x.ToString().Contains(filter.Text,StringComparison.OrdinalIgnoreCase)).Take(12))
            results.Children.Add(Tile(Column(Accent(v[1].ToString()),Text(v[0]+"    "+v[2]))));
        foreach(var v in Items("history").Where(x=>x.ToString().Contains(filter.Text,StringComparison.OrdinalIgnoreCase)))
        {
            var result=Column(Text(v[1]?.ToString()??"",16,true),Text(v[2]+"   ·   "+v[4]+"   "+v[6],13));
            var path=v[5]?.ToString();
            if(File.Exists(path))result.Children.Add(Row(Btn("Play",()=>Play(path)),Btn("Show in Explorer",()=>RevealFile(path)),Btn("Share",()=>Share(path))));
            results.Children.Add(Tile(result));
        }
        if(results.Children.Count==0)results.Children.Add(Empty("\uE81C","No results","Try another search or start a batch."));
        }
        filter.TextChanged+=(_,_)=>Filter();Filter();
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
        var profile=Profile();
        var preset=Pick("Posting window","Custom","Custom","Weekdays","Weekends","Evenings","Random");
        var start=Number("Start hour",9);var end=Number("End hour",18,1,24);
        var suggestions=Column();
        void Suggest(){
            suggestions.Children.Clear();
            var groups=Items("metrics").Where(v=>v[0].ToString()==target.SelectedItem.ToString()&&v[3]!=null)
                .GroupBy(v=>int.Parse(v[2].ToString().Substring(11,2))).Where(g=>g.Count()>=2)
                .OrderByDescending(g=>g.Average(v=>N(v,3))).ThenByDescending(g=>g.Count()).ToArray();
            if(groups.Length<2){
                suggestions.Children.Add(Text("For time suggestions, refresh Analytics with two posts in each of two different hours for this platform.",13));return;
            }
            suggestions.Children.Add(Text("Suggested local times · ranked by mean lifetime views",14,true));
            foreach(var group in groups.Take(2)){
                int hour=group.Key;
                suggestions.Children.Add(Btn($"{hour:D2}:00   ·   {group.Average(v=>N(v,3)):N0} views across {group.Count()} posts",()=>{
                    var stamp=(day.Date?.Date??DateTime.Today).AddHours(hour);
                    if(stamp<=DateTime.Now)stamp=DateTime.Today.AddDays(1).AddHours(hour);
                    day.Date=new DateTimeOffset(stamp);time.Time=stamp.TimeOfDay;
                    jitter.SelectedIndex=preset.SelectedIndex=0;
                }));
            }
        }
        target.SelectionChanged+=(_,_)=>Suggest();Suggest();
        var add=Btn("Schedule post",()=>{
            if(day.Date==null || string.IsNullOrWhiteSpace(source.Text)){Notice("Choose a date and video.");return;}
            var when=day.Date.Value.Date.Add(time.Time);
            week=when.Date;
            Send("schedule",source.Text,new{target=Value(target),profile=Value(profile),visibility=S("visibility"),
                jitter=Value(jitter),preset=Value(preset),start=Num(start),end=Num(end),when=when.ToString("yyyy-MM-ddTHH:mm",System.Globalization.CultureInfo.InvariantCulture)});
        },true);
        panel.Children.Add(Tile(Column(source,Adaptive(day,time,jitter),Adaptive(target,profile),Adaptive(preset,start,end),
            Text("Custom uses the time above. Other presets select a random time on the first matching day. Evenings use 18:00–22:00.",13),
            suggestions,
            Text("One whole video. A random delay adds up to the selected minutes. Keep the app running. Overdue posts wait for an available slot.",13),add)));
        panel.Children.Add(Row(Btn("Previous",()=>{week=week.AddDays(-7);Render(false);}),
            Btn("Today",()=>{week=DateTime.Today;Render(false);}),Btn("Next",()=>{week=week.AddDays(7);Render(false);}),
            Text(week.ToString("d MMM")+" – "+week.AddDays(6).ToString("d MMM yyyy"),17,true)));
        foreach(var date in Enumerable.Range(0,7).Select(i=>week.AddDays(i))){
            var key=date.ToString("yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture);
            var content=Column(date==DateTime.Today?Accent("Today   ·   "+date.ToString("ddd d MMM")):Text(date.ToString("ddd d MMM"),15,true));
            foreach(var job in Items("jobs").Where(j=>j["due"].ToString().StartsWith(key))){
                string id=job["id"].ToString(),state=job["state"].ToString();
                var item=Column(Text(job["due"].ToString().Substring(11,5)+"    "+Label(job["target"].ToString())+
                    "    ·    "+job["profile"]+"    ·    "+state,14,true),Text(Short(job["source"].ToString()),13));
                var src=job["source"].ToString();
                item.ContextFlyout=Actions(("Copy source",()=>Copy(src)),("Use in new post",()=>source.Text=src));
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
    FrameworkElement Reset(FrameworkElement control,Action restore){
        var reset=WindowFrame.IconButton("\uE777","Reset to default",restore);
        if(control is ToggleSwitch toggle){
            var title=toggle.Header.ToString();
            toggle.Header=null;toggle.Tag=title;
            toggle.MinWidth=0;
            toggle.OnContent=toggle.OffContent="";
            Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(toggle,title);
            var row=Split(Text(title),toggle,reset);
            row.ColumnDefinitions[1].Width=row.ColumnDefinitions[2].Width=GridLength.Auto;
            row.MinHeight=48;
            return row;
        }
        control.MinHeight=56;reset.VerticalAlignment=VerticalAlignment.Bottom;
        var line=Split(control,reset);line.ColumnDefinitions[1].Width=GridLength.Auto;return line;
    }
    void Settings(StackPanel panel){
        panel.Spacing=4;
        sections.Clear();
        var search=localSearch=new TextBox{MaxWidth=320,Margin=new Thickness(0,0,0,12),HorizontalAlignment=HorizontalAlignment.Left,VerticalContentAlignment=VerticalAlignment.Center,MinHeight=36,PlaceholderText="Find a setting",CornerRadius=new CornerRadius(4)};
        panel.SizeChanged+=(_,e)=>search.Width=Math.Min(320,e.NewSize.Width);
        panel.Children.Add(search);
        search.TextChanged+=(_,_)=>{
            foreach(var pair in sections)pair.Value.Visibility=(pair.Key+" "+pair.Value.Tag).Contains(search.Text,StringComparison.OrdinalIgnoreCase)?Visibility.Visible:Visibility.Collapsed;
        };
        if(Pref("changed")!="")panel.Children.Add(Text("Recently changed   ·   "+Pref("changed"),13));
        var theme=Pick("Appearance",chrome.Root.RequestedTheme==ElementTheme.Default?"System":chrome.Root.RequestedTheme.ToString(),"System","Light","Dark");
        theme.SelectionChanged+=(_,_)=>{
            Reveal(host);
            chrome.Root.RequestedTheme=new[]{ElementTheme.Default,ElementTheme.Light,ElementTheme.Dark}[theme.SelectedIndex];
            try{File.WriteAllText(themePath,chrome.Root.RequestedTheme.ToString());}catch(Exception){Notice("Could not save appearance.");}
        };
        Section(panel,0,"\uE790","Theme, accent colour and dashboard",Column(theme,Row(Btn("Accent colour",Colour)),Row(Btn("System theme",()=>theme.SelectedIndex=0),Btn("Dashboard cards",Arrange))));
        ToggleSwitch Setting(string title,string key)=>new(){Header=title,IsOn=Bool(key)};
        var tray=Setting("Close to system tray","tray");var notify=Setting("Batch notifications","notify");
        var updates=Setting("Automatic update checks","update");
        NumberBox Limit(string name,string key)=>new(){Header=name,Minimum=1,Maximum=100,Value=int.Parse(S(key)),SpinButtonPlacementMode=NumberBoxSpinButtonPlacementMode.Inline};
        var yt=Limit("YouTube","youtube");var tt=Limit("TikTok","tiktok");
        Section(panel,1,"\uE787","Daily limits, tray and updates",Column(Text("Maximum daily attempts per destination, including jobs held for review. Manual batches and channel rules are separate.",13),
            Adaptive(Reset(yt,()=>yt.Value=3),Reset(tt,()=>tt.Value=3)),Reset(tray,()=>tray.IsOn=false),Reset(notify,()=>notify.IsOn=true),Reset(updates,()=>updates.IsOn=true),Btn("Save preferences",()=>{
                if(!double.IsFinite(yt.Value)||!double.IsFinite(tt.Value)){Notice("Enter a daily limit.");return;}
                Send("settings","",new{youtube=(int)yt.Value,tiktok=(int)tt.Value,tray=tray.IsOn,notify=notify.IsOn,update=updates.IsOn});
            },true)));
        var startup=Setting("Launch at sign-in","startup");
        startup.Toggled+=(_,_)=>Send("startup","",new{enable=startup.IsOn});
        var advanced=Toggle("Advanced mode",Option("advanced"));var awake=Toggle("Stay awake during jobs",Option("awake"));
        var tags=Number("Random hashtags per video",data["options"]["randomTags"].GetValue<int>(),0,20);
        var original=Toggle("Original hashtags",Option("originalTags"));
        var visibility=VisibilityPick();
        visibility.Width=192;visibility.HorizontalAlignment=HorizontalAlignment.Left;
        visibility.IsEnabled=!Bool("busy");
        visibility.SelectionChanged+=(_,_)=>{
            if(visibility.SelectedIndex>=0&&Value(visibility)!=S("visibility"))
                Send("visibility",Value(visibility));
        };
        Section(panel,2,"\uE714","YouTube visibility, startup and hashtags",Column(visibility,Text("Applies to new batches, scheduled posts and all channel rules. Existing schedules keep their visibility.",13),Reset(advanced,()=>advanced.IsOn=false),Reset(awake,()=>awake.IsOn=false),Reset(startup,()=>startup.IsOn=false),Reset(original,()=>original.IsOn=true),Reset(tags,()=>tags.Value=0),
            Row(Btn("Apply",()=>Send("options","",new{advanced=advanced.IsOn,awake=awake.IsOn,randomTags=Num(tags),originalTags=original.IsOn}),true),
            Btn("Edit hashtags.txt",()=>Send("hashtags")),Btn("Processing",Video))));
        Section(panel,3,"\uE7F8","Explorer, Windows Hello, mini mode and shortcuts",Integration());
        var measurement=Text("Measure UI rendering during interaction.",13);
        int parallel=Math.Clamp(Environment.ProcessorCount/4,1,4);
        if(Advanced)Section(panel,4,"\uE90F","Storage, diagnostics, presets and performance",Column(
            Text($"{Environment.ProcessorCount} logical processors   ·   Suggested parallel downloads {parallel}",13),
            Row(Btn("Use suggestion",()=>Send("options","",new{parallel})),Btn("Import preset",()=>Portable(true)),Btn("Export preset",()=>Portable(false))),
            measurement,Btn("Measure animation timing",()=>MeasureMotion(measurement)),
            Row(Btn("Automation",Preferences),Btn("Backup",()=>Send("backup")),Btn("Diagnostics",()=>Send("diagnostics"))),
            Text(S("free")+" GB free   ·   Local queue estimate "+S("forecast")+" GB   ·   "+S("savings")+" MB recoverable"),
            Row(Btn("Clean old files",()=>Send("cleanup")),Btn("Repair files",()=>Send("repair")),Btn("Rollback",()=>Send("rollback"))),
            Text(S("versions"),13),Gpu()));
        updateStatus.Text=S("updateText");
        var updateLine=Text(S("updateText"));
        updateStatus=updateLine;
        checkUpdates=Btn("Check for updates",()=>Send("check"));
        RefreshUpdateButton();
        var tools=Column(Text("Auto Post Engine   ·   0.6.1",17,true),
            new HyperlinkButton{Content="Icons by Icons8",NavigateUri=new Uri("https://icons8.com/")},
            Row(Btn("Account setup",Accounts),checkUpdates,Btn("What’s new",Changes)),updateLine);
        if(data["offer"].AsObject().Count>0)tools.Children.Add(Btn("Download and install",async ()=>{
            if(await Ask("Install release?",Text("The verified installer will run when idle. Back up before downgrading."),"Continue"))Send("install");
        },true));
        var bottom=Row(Btn("Exit app",()=>{if(!Bool("busy"))Quit();else Notice("Stop the batch before exiting.");}));
        if(File.Exists(Path.Combine(Home,"unins000.exe")))bottom.Children.Add(Btn("Uninstall",Uninstall));
        tools.Children.Add(bottom);Section(panel,5,"\uE946","Version, changelog and uninstall",tools);
    }
}
