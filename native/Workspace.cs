using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.Storage.Pickers;

namespace Studio;
internal sealed partial class Shell
{
    static Expander Fold(string title,string glyph,FrameworkElement content,string caption=""){
        var label=Column(Text(title,14,caption!=""));label.Spacing=2;label.VerticalAlignment=VerticalAlignment.Center;
        if(caption!="")label.Children.Add(Text(caption,13));
        var header=Split(new Outline(glyph),label);
        header.ColumnDefinitions[0].Width=GridLength.Auto;
        header.MinHeight=caption==""?44:64;
        header.Margin=new Thickness(8,2,8,2);
        return new Expander{Header=header,Content=content,CornerRadius=new CornerRadius(4),
            HorizontalAlignment=HorizontalAlignment.Stretch,HorizontalContentAlignment=HorizontalAlignment.Stretch};
    }
    static readonly string[] widgets={"Overview","Coming up","Recent videos","This week","Storage","Activity"};
    string[] Order()=>Pref("widgets",string.Join("|",widgets)).Split('|').Where(widgets.Contains).Concat(widgets).Distinct().ToArray();
    async void Arrange(){
        var list=new ListView{CanDragItems=true,CanReorderItems=true,AllowDrop=true,SelectionMode=ListViewSelectionMode.None};
        foreach(var title in Order())list.Items.Add(new CheckBox{Content=title,IsChecked=!On("hide"+title)});
        if(!await Ask("Customise dashboard",Column(Text("Drag to arrange. Tick the cards you want to see."),list)))return;
        var items=list.Items.Cast<CheckBox>().ToArray();
        Save("widgets",string.Join("|",items.Select(c=>c.Content)));
        foreach(var item in items)Save("hide"+item.Content,item.IsChecked==true?"false":"true");
        Render(false);
    }
    string LiveText()=>string.Join("   ·   ",new[]{StatusMessage(),S("percent"),S("eta")}.Where(x=>x!=""));
    FrameworkElement Week(){
        var row=Row();row.Spacing=5;
        var result=Text("Select a day to see posted videos",13);
        var days=data["week"].AsObject();
        int max=Math.Max(1,days.Max(d=>d.Value.GetValue<int>()));
        foreach(var pair in days){
            int n=pair.Value.GetValue<int>();
            var day=DateTime.ParseExact(pair.Key,"yyyy-MM-dd",System.Globalization.CultureInfo.InvariantCulture);
            string label=$"{day:ddd d MMM}   ·   {n} posted";
            var b=Btn("",()=>result.Text=label);
            b.Content=Column(new Border{Style=StyleFor("Indicator"),Height=4+54.0*n/max,Width=14},Text(day.ToString("ddd"),12));
            b.Style=StyleFor("ChromeButton");b.Padding=new Thickness(6);
            ToolTipService.SetToolTip(b,label);row.Children.Add(b);
        }
        return DashboardCard(Text("Posts in the last 7 days",20,true),row,result);
    }
    FrameworkElement RecentVideos(){
        var row=Row();
        foreach(var v in Items("history").Take(8)){
            string src=v[0].ToString(),output=v[5]?.ToString();
            string file=File.Exists(output)?output:src;
            var b=Btn("",()=>{if(File.Exists(file))Play(file);else Copy(src);});
            var title=Text(v[1]?.ToString()??src,13,true);title.MaxLines=2;title.Width=150;title.TextTrimming=TextTrimming.CharacterEllipsis;
            b.Content=Column(Preview(file,150),title,Text(File.Exists(file)?"Play output":"Copy source",12));row.Children.Add(b);
        }
        if(row.Children.Count==0)return DashboardCard(Text("Recent videos",20,true),Text("Finished videos appear here.",13),Btn("Open queue",()=>Go(1)));
        return DashboardCard(Text("Recent videos",20,true),new ScrollViewer{Content=row,HorizontalScrollMode=ScrollMode.Enabled,
            HorizontalScrollBarVisibility=ScrollBarVisibility.Auto,VerticalScrollMode=ScrollMode.Disabled});
    }
    readonly string[] groups={"Personalisation","Calendar and notifications","Video defaults","Windows integration","Automation and recovery","About and updates"};
    string focusGroup="";
    readonly Dictionary<string,Expander> sections=new();
    static readonly string[][] keywords={
        new[]{"Appearance","Accent colour","Dashboard cards"},
        new[]{"Daily limits","YouTube","TikTok","Close to system tray","Batch notifications","Automatic update checks"},
        new[]{"YouTube visibility","Advanced mode","Stay awake during jobs","Launch at sign-in","Random hashtags per video","Original hashtags","Processing"},
        new[]{"Start in mini mode","Show window with Ctrl+Alt+P","Add videos from File Explorer","Efficiency mode when hidden and idle","Windows Hello on launch"},
        new[]{"Import preset","Export preset","Automation","Backup","Diagnostics","Clean old files","Repair files","Rollback","Storage"},
        new[]{"Account setup","Check for updates","Exit app","Uninstall"}
    };
    static readonly Dictionary<string,int> targets=new(){
        ["Paste a video link"]=1,
        ["Follow a channel"]=2,["Review inbox"]=2,["Check every (hours)"]=2,
        ["Posting window"]=3,["Random delay (minutes)"]=3,["Local time"]=3,["Schedule post"]=3
    };
    IEnumerable<string> Matches(string input){
        var words=input.Trim().Split(' ',StringSplitOptions.RemoveEmptyEntries);
        return Commands().Where(x=>words.All(w=>x.Contains(w,StringComparison.OrdinalIgnoreCase)))
            .OrderByDescending(x=>x.Equals(input.Trim(),StringComparison.OrdinalIgnoreCase))
            .ThenByDescending(x=>x.StartsWith(input.Trim(),StringComparison.OrdinalIgnoreCase));
    }
    static FrameworkElement Locate(FrameworkElement element,string query){
        var name=element switch{
            ToggleSwitch t=>t.Header??t.Tag,ComboBox c=>c.Header??c.Tag,NumberBox n=>n.Header??n.Tag,
            TextBox t=>t.PlaceholderText,TimePicker t=>t.Header,Button b=>b.Content,TextBlock t=>t.Text,_=>null
        };
        if(query!=""&&name is string s&&s==query)return element;
        if(element is Grid grid && query!="" && grid.Children.OfType<StackPanel>()
            .SelectMany(p=>p.Children.OfType<Control>()).FirstOrDefault(c=>c.Tag as string==query) is Control editor)return editor;
        if(element is Panel panel){
            foreach(var child in panel.Children.OfType<FrameworkElement>()){
                var match=Locate(child,query);
                if(match!=null)return match;
            }
        }else if(element is Border border&&border.Child is FrameworkElement body)return Locate(body,query);
        else if(element is ScrollViewer scroll&&scroll.Content is FrameworkElement view)return Locate(view,query);
        return null;
    }
    void Jump(FrameworkElement root,string query){
        DispatcherQueue.TryEnqueue(()=>{
            if(root.XamlRoot==null)return;
            var item=Locate(root,query)??root;
            item.StartBringIntoView(new BringIntoViewOptions{AnimationDesired=!reduced,VerticalAlignmentRatio=.3});
            if(item is Control control&&control.IsEnabled)control.Focus(FocusState.Keyboard);
            if(!entranceTime.IsRunning)Reveal(item);
        });
    }
    string focusItem="";
    IEnumerable<string> Commands(){
        var recent=Pref("recent").Split('|').Where(x=>x!="");
        return recent.Concat(groups.Where(x=>On("fav"+x))).Concat(names)
            .Concat(new[]{"Accounts","Help","What’s new","Mini mode","Choose files","Customise dashboard","Video options","Refresh analytics"})
            .Concat(groups).Concat(targets.Keys).Concat(keywords.SelectMany(x=>x)).Distinct();
    }
    bool RunCommand(string query){
        if(Commands().Contains(query))Save("recent",string.Join("|",new[]{query}.Concat(Pref("recent").Split('|')).Distinct().Take(4)));
        if(targets.TryGetValue(query,out int destination)){
            Go(destination);Jump((FrameworkElement)host.Children[0],query);return true;
        }
        int group=Array.FindIndex(keywords,items=>items.Contains(query));
        focusItem=group<0?"":query;
        if(group>=0)query=groups[group];
        if(groups.Contains(query)){
            if(query==groups[4]&&!Advanced){Notice("Turn on Advanced mode in Video defaults first.");query=groups[2];focusItem="Advanced mode";}
            focusGroup=query;Go(6);return true;
        }
        switch(query){
            case "Choose files":Go(1);Files();return true;
            case "Customise dashboard":Go(0);Arrange();return true;
            case "Video options":Video();return true;
            case "Refresh analytics":Go(4);Send("analytics",S("links"));return true;
        }
        return false;
    }
    void Section(StackPanel panel,int index,string glyph,string subtitle,FrameworkElement body){
        var title=groups[index];
        var star=new CheckBox{Content="Show in search favourites",IsChecked=On("fav"+title),
            Margin=new Thickness(0,8,0,0),FontSize=13};
        star.Click+=(_,_)=>Save("fav"+title,star.IsChecked==true?"true":"false");
        var content=Column(body,star);
        content.Spacing=0;
        content.Margin=new Thickness(4,0,4,0);
        if(body is StackPanel stack)stack.Spacing=2;
        var section=Fold(title,glyph,content,subtitle);
        sections[title]=section;section.Tag=subtitle+" "+string.Join(" ",keywords[index]);
        section.IsExpanded=focusGroup==title||On("open"+title);
        section.Expanding+=(_,_)=>{Reveal(content);Save("open"+title,"true");};
        section.Collapsed+=(_,_)=>{crumb.Text="";Save("open"+title,"false");};
        if(focusGroup==title){
            var item=focusItem;
            focusGroup=focusItem="";
            section.Loaded+=(_,_)=>Jump(item==""?section:content,item);
        }
        panel.Children.Add(section);
    }
    async void Portable(bool import){
        try{
            var allowed=new Dictionary<string,int[]>{{"parallel",new[]{1,2,3,4}},{"retries",new[]{0,1,2}},{"bandwidth",new[]{0,2,5,10}},{"randomTags",Enumerable.Range(0,21).ToArray()}};
            var preset=new JsonObject();
            foreach(var name in allowed.Keys)preset[name]=data["options"][name].DeepClone();
            if(import){
                var picker=new FileOpenPicker();picker.FileTypeFilter.Add(".json");
                WinRT.Interop.InitializeWithWindow.Initialize(picker,Handle);
                var file=await picker.PickSingleFileAsync();if(file==null)return;
                if(new FileInfo(file.Path).Length>10000)throw new FormatException();
                var parsed=JsonNode.Parse(await File.ReadAllTextAsync(file.Path));
                foreach(var pair in allowed){
                    int number=parsed[pair.Key].GetValue<int>();
                    if(!pair.Value.Contains(number))throw new FormatException();
                    preset[pair.Key]=number;
                }
                if(await Ask("Apply preset?",Text(string.Join("\n",preset.Select(x=>x.Key+"   ·   "+x.Value))),"Apply"))Send("options","",preset);
            }else{
                var picker=new FileSavePicker{SuggestedFileName="Auto Post Engine settings"};
                picker.FileTypeChoices.Add("Settings",new[]{".json"});
                WinRT.Interop.InitializeWithWindow.Initialize(picker,Handle);
                var file=await picker.PickSaveFileAsync();
                if(file!=null){await File.WriteAllTextAsync(file.Path,preset.ToJsonString());Notice("Preset saved.");}
            }
        }catch(Exception){Notice("Could not read or write this preset. Check its values and file permissions.");}
    }
    StackPanel Integration(){
        var body=Column();
        void Setting(string key,string label){
            var toggle=Toggle(label,On(key));
            bool changing=false;
            toggle.Toggled+=async(_,_)=>{
                if(changing)return;
                changing=true;toggle.IsEnabled=false;
                bool on=toggle.IsOn;
                try{
                    if(key=="hello"&&!await Verify())throw new Exception("Windows Hello verification failed or is unavailable.");
                    if(key=="hot"&&!Hotkey(Handle,on))throw new Exception("Ctrl+Alt+P is already in use.");
                    if(key=="explorer")Explorer(on);
                    Save(key,on?"true":"false");
                    DesktopState();
                }catch(Exception e){toggle.IsOn=!on;Notice(e.Message);}
                finally{changing=false;toggle.IsEnabled=true;}
            };
            string hint=key switch{
                "mini"=>"Applies the next time you open the app.",
                "hello"=>"Protects the window only. Scheduled work can continue in the tray.",
                _=>""
            };
            body.Children.Add(EditorRow(toggle,()=>toggle.IsOn=false,hint));
        }
        Setting("mini","Start in mini mode");
        Setting("hot","Show window with Ctrl+Alt+P");
        Setting("explorer","Add videos from File Explorer");
        Setting("eco","Efficiency mode when hidden and idle");
        Setting("hello","Windows Hello on launch");
        return body;
    }
}
