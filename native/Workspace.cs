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
        var label=Column(Text(title,14,true));label.Spacing=2;
        if(caption!="")label.Children.Add(Text(caption,12));
        return new Expander{Header=Row(new FontIcon{Glyph=glyph,FontSize=17,Width=26},label),Content=content,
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
    string LiveText()=>string.Join("   ·   ",new[]{S("status"),S("percent"),S("eta")}.Where(x=>x!=""));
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
        return Tile(Column(Text("Posts in the last 7 days",18,true),row,result));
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
        if(row.Children.Count==0)return Empty("\uE714","Recent videos","Finished videos appear here.");
        return Tile(Column(Text("Recent videos",18,true),new ScrollViewer{Content=row,HorizontalScrollMode=ScrollMode.Enabled,
            HorizontalScrollBarVisibility=ScrollBarVisibility.Auto,VerticalScrollMode=ScrollMode.Disabled}));
    }
    readonly string[] groups={"Personalisation","Calendar and notifications","Video defaults","Windows integration","Automation and recovery","About and updates"};
    string focusGroup="";
    readonly Dictionary<string,Expander> sections=new();
    IEnumerable<string> Commands(){
        var recent=Pref("recent").Split('|').Where(x=>x!="");
        return recent.Concat(groups.Where(x=>On("fav"+x))).Concat(names)
            .Concat(new[]{"Accounts","Help","What’s new","Mini mode","Choose files","Customise dashboard","Video options","Refresh analytics"})
            .Concat(groups).Distinct();
    }
    bool RunCommand(string query){
        if(Commands().Contains(query))Save("recent",string.Join("|",new[]{query}.Concat(Pref("recent").Split('|')).Distinct().Take(4)));
        if(groups.Contains(query)){
            if(query==groups[4]&&!Advanced){Notice("Turn on Advanced mode in Video defaults first.");query=groups[2];}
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
        var star=Btn(On("fav"+title)?"Remove from favourites":"Favourite",()=>{});
        star.Click+=(_,_)=>{
            Save("fav"+title,On("fav"+title)?"false":"true");
            star.Content=On("fav"+title)?"Remove from favourites":"Favourite";
        };
        var section=Fold(title,glyph,Column(body,star),subtitle);
        sections[title]=section;section.Tag=subtitle;
        section.IsExpanded=focusGroup==title||On("open"+title);
        section.Expanding+=(_,_)=>{crumb.Text="›   "+title;Save("open"+title,"true");};
        section.Collapsed+=(_,_)=>{crumb.Text="";Save("open"+title,"false");};
        if(focusGroup==title){
            focusGroup="";crumb.Text="›   "+title;
            section.Loaded+=(_,_)=>{section.StartBringIntoView();Pop(section);};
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
                    Save("changed",label+"   ·   "+DateTime.Now.ToString("g"));
                    DesktopState();
                }catch(Exception e){toggle.IsOn=!on;Notice(e.Message);}
                finally{changing=false;toggle.IsEnabled=true;}
            };
            body.Children.Add(Adaptive(toggle,Btn("Reset",()=>toggle.IsOn=false)));
        }
        Setting("mini","Start in mini mode");
        Setting("hot","Show window with Ctrl+Alt+P");
        Setting("explorer","Add videos from File Explorer");
        Setting("eco","Efficiency mode when hidden and idle");
        Setting("hello","Windows Hello on launch");
        body.Children.Add(Text("Launch preferences apply next time. Hello protects the window only. Scheduled work can continue in the tray.",13));
        return body;
    }
}
