using System;
using System.Linq;
using System.IO;
using System.Diagnostics;
using System.Text.Json.Nodes;
using System.Threading.Tasks;
using System.Runtime.InteropServices;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Windows.Storage.Pickers;
using Windows.Media.Core;
using Windows.Media.Playback;
using Microsoft.UI.Xaml.Input;
using System.Collections.Generic;

namespace Studio;
internal sealed partial class Shell
{
    [ComImport,Guid("EA1AFB91-9E28-4B86-90E9-9E9F8A5EEFAF"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ITaskbar {
        void HrInit(); void AddTab(IntPtr hwnd);void DeleteTab(IntPtr hwnd);void ActivateTab(IntPtr hwnd);
        void SetActiveAlt(IntPtr hwnd);void MarkFullscreenWindow(IntPtr hwnd,bool on);
        void SetProgressValue(IntPtr hwnd,ulong value,ulong total);void SetProgressState(IntPtr hwnd,int state);
    }
    ITaskbar taskbar;
    void TaskProgress(bool busy,int percent){
        try{
            if(taskbar==null){
                taskbar=(ITaskbar)Activator.CreateInstance(Type.GetTypeFromCLSID(new Guid("56FDF344-FD6D-11D0-958A-006097C9A090")));
                taskbar.HrInit();
            }
            var hwnd=WinRT.Interop.WindowNative.GetWindowHandle(this);
            taskbar.SetProgressState(hwnd,busy?2:0);
            if(busy)taskbar.SetProgressValue(hwnd,(ulong)Math.Clamp(percent,0,100),100);
        }catch(Exception){}
    }
    void ApplyAccent(string hex){
        if(!uint.TryParse(hex,System.Globalization.NumberStyles.HexNumber,null,out var rgb))return;
        var color=Windows.UI.Color.FromArgb(255,(byte)(rgb>>16),(byte)(rgb>>8),(byte)rgb);
        foreach(string key in new[]{"AccentFillColorDefaultBrush","AccentFillColorSecondaryBrush","AccentTextFillColorPrimaryBrush"})
            chrome.Root.Resources[key]=new SolidColorBrush(color);
    }
    async Task<bool> Ask(string title,FrameworkElement body,string ok="Save",string close="Cancel",TextBox verify=null){
        if(dialog||nav.XamlRoot==null)return false;
        dialog=true;
        try{
            var d=new ContentDialog{Title=title,Content=new ScrollViewer{Content=body,MaxHeight=Math.Max(220,nav.ActualHeight-230)},
                PrimaryButtonText=ok,CloseButtonText=close,XamlRoot=nav.XamlRoot,RequestedTheme=chrome.Root.RequestedTheme};
            if(verify!=null){
                d.IsPrimaryButtonEnabled=false;
                verify.TextChanged+=(_,_)=>d.IsPrimaryButtonEnabled=verify.Text=="UNINSTALL";
            }
            return await d.ShowAsync()==ContentDialogResult.Primary;
        }finally{dialog=false;}
    }
    static ToggleSwitch Toggle(string title,bool on)=>new(){Header=title,IsOn=on};
    static NumberBox Number(string title,double value,double min=0,double max=23)=>new(){
        Header=title,Value=value,Minimum=min,Maximum=max,SpinButtonPlacementMode=NumberBoxSpinButtonPlacementMode.Inline};
    static int Num(NumberBox box)=>double.IsFinite(box.Value)?(int)Math.Clamp(box.Value,box.Minimum,box.Maximum):(int)box.Minimum;
    static TextBox Input(string header,string value="")=>new(){Header=header,Text=value,TextWrapping=TextWrapping.Wrap};
    static Border Empty(string icon,string title,string detail)=>Tile(Column(
        Text(title,15,true),Text(detail,13)));
    async void Accounts(){
        if(data==null||Bool("busy")||dialog){Notice("Finish the active batch before changing accounts.");return;}
        var browser=Pick("Browser",S("browser"),"Auto","Edge","Chrome","Brave");
        bool first=Bool("first");
        var profile=Profile();
        if(first)profile.SelectedIndex=0;
        var feedback=Text("YouTube uses your Google Account email and password. TikTok accepts a username or email and password. Enter them in the service’s own window.");
        var list=Column();
        JsonNode priorAccounts=null,priorProfiles=null;
        void Sync(){
            if(JsonNode.DeepEquals(priorAccounts,data["accounts"])&&JsonNode.DeepEquals(priorProfiles,data["identities"]))return;
            priorAccounts=data["accounts"];priorProfiles=data["identities"];FillAccounts(list);
        }
        Sync();
        var controls=Column(list,feedback);
        if(!first)controls.Children.Add(Split(profile,browser));
        var buttons=Row();
        foreach(string service in new[]{"youtube","tiktok"}){
            buttons.Children.Add(Btn(service=="youtube"?"YouTube":"TikTok",()=>{
                var area=Microsoft.UI.Windowing.DisplayArea.GetFromWindowId(AppWindow.Id,Microsoft.UI.Windowing.DisplayAreaFallback.Primary).WorkArea;
                var pos=AppWindow.Position;
                var size=AppWindow.Size;
                double scale=chrome.Scale;
                int w=Math.Min(area.Width,(int)(560*scale)),h=Math.Min(area.Height,(int)(720*scale));
                int x=Math.Clamp(pos.X+(size.Width-w)/2,area.X,area.X+area.Width-w);
                int y=Math.Clamp(pos.Y+(size.Height-h)/2,area.Y,area.Y+area.Height-h);
                var popup=new[]{(int)(x/scale),(int)(y/scale),(int)(w/scale),(int)(h/scale)};
                Send("login",service,new{profile=Value(profile),browser=Value(browser),popup});
            }));
        }
        var cancel=Btn("Cancel sign-in",()=>Send("cancelLogin"));
        var statusLine=Text("");
        var warning=new InfoBar{Severity=InfoBarSeverity.Error,IsClosable=false};
        var timer=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(250)};
        timer.Tick+=(_,_)=>{
            if(data==null)return;
            Sync();
            bool waiting=data["login"]!=null;
            list.IsHitTestVisible=!waiting;
            browser.IsEnabled=profile.IsEnabled=buttons.IsHitTestVisible=!waiting;
            foreach(Button b in buttons.Children)b.IsEnabled=!waiting;
            cancel.Visibility=waiting?Visibility.Visible:Visibility.Collapsed;
            bool failed=!waiting && (S("notice").Contains("credentials",StringComparison.OrdinalIgnoreCase)||S("notice").Contains("Sign-in failed"));
            warning.Message=failed?S("notice"):"";warning.IsOpen=failed;
            statusLine.Text=failed?"":waiting?"Complete sign-in in the provider window…":S("notice");
        };
        timer.Start();
        controls.Children.Add(buttons);controls.Children.Add(cancel);controls.Children.Add(statusLine);controls.Children.Add(warning);
        bool save=await Ask(first?"Connect accounts":"Manage accounts",controls,"Done",first?"Later":"Cancel");
        timer.Stop();
        if(data==null)return;
        if(save&&data["login"]==null&&!data["accounts"].AsObject().Any(pair=>pair.Key.EndsWith(" · "+Value(profile)+" · "+Value(browser),StringComparison.OrdinalIgnoreCase))){
            Notice("No credentials saved. Connect YouTube or TikTok in Accounts.");
        }
        if((save||first)&&data["login"]==null)Send("setup","",new{profile=Value(profile),browser=Value(browser)});
    }
    async void Changes(){
        var dir=Path.Combine(Home,"releases");
        if(!Directory.Exists(dir))return;
        var notes=Column();
        foreach(var file in Directory.GetFiles(dir,"v*.md").Where(f=>Version.TryParse(Path.GetFileNameWithoutExtension(f).Substring(1),out _)).OrderByDescending(x=>x))
            notes.Children.Add(new Expander{Header=Path.GetFileNameWithoutExtension(file),
                HorizontalAlignment=HorizontalAlignment.Stretch,IsExpanded=file.EndsWith("v0.6.2.md"),
                Content=Text(File.ReadAllText(file).Replace("**","").Replace("## ",""))});
        await Ask("What’s new",notes,"","Close");
    }
    async void Help(string query=""){
        string[] tips={"Queue · Paste links or choose local files. Use Ctrl or Shift to select videos, then edit their details together.",
          "Accounts · Connect YouTube or TikTok. Reopen Accounts to add another slot. Sign in directly on the platform. Processing only never uploads.",
          "Calendar · Choose a future date, local time and platform. Review interrupted jobs before re-adding.",
          "Channels · Follow a profile to review unseen videos. Enable automatic posting only for videos you are authorised to publish.",
          "Hashtags · Edit hashtags.txt in Settings. Choose the number of tags to sample for each video. Use {title} to keep the original name.",
          "Analytics · Set APE_YOUTUBE_API_KEY or APE_TIKTOK_TOKEN in your user environment and restart. TikTok needs video.list and user.info.stats for follower counts.",
          "Automation · Enable Advanced in Settings for quiet hours, watch folders and maintenance. Keep the app or its tray worker running.",
          "Updates · Use Settings to check releases, repair the installed files or roll back. Back up your settings before downgrading.",
          "Playback · Hover local videos for a silent preview. Choose Play for controls. Remote links load thumbnails on request."};
        var input=Input("Search help",query);var results=Column();
        void Filter(){
            results.Children.Clear();
            foreach(string tip in tips.Where(t=>t.Contains(input.Text,StringComparison.OrdinalIgnoreCase)))results.Children.Add(Tile(Text(tip)));
            if(results.Children.Count==0)results.Children.Add(Text("No matching help topics."));
        }
        input.TextChanged+=(_,_)=>Filter();Filter();
        await Ask("Help centre",Column(input,results),"","Done");
    }
    async void Uninstall(){
        var typing=Input("Type UNINSTALL to confirm");
        var preferences=Toggle("Settings, history and calendar",false);var accounts=Toggle("Account profiles",false);
        var cache=Toggle("Temporary files",false);var videos=Toggle("Downloaded and processed videos",false);
        if(await Ask("Uninstall Auto Post Engine",Column(Text("Also permanently remove the selected data from the app folder. Other files will be kept."),
            preferences,accounts,cache,videos,typing),"Uninstall","Cancel",typing) && typing.Text=="UNINSTALL" && !Bool("busy")){
            var args="/VERYSILENT /NORESTART /WAITFORAPP=1 /REMOVECACHE="+Convert.ToInt32(cache.IsOn)+" /REMOVESETTINGS="+Convert.ToInt32(preferences.IsOn)+
                " /REMOVEACCOUNTS="+Convert.ToInt32(accounts.IsOn)+" /REMOVEVIDEOS="+Convert.ToInt32(videos.IsOn);
            try{
                Process.Start(new ProcessStartInfo(Path.Combine(Home,"unins000.exe"),args){
                    WorkingDirectory=Path.GetTempPath(),UseShellExecute=true});
            }catch(Exception ex){Notice("Could not start uninstall. "+ex.Message);return;}
            Quit();
        }
    }
    async void Preferences(){
        var o=data["options"];
        int I(string key)=>o[key].GetValue<int>();
        var quiet=Toggle("Quiet hours",Option("quiet"));var start=Number("Start hour",I("quietStart"));var end=Number("End hour",I("quietEnd"));
        var missed=Pick("Over 15 minutes late",o["missed"].ToString(),"Catch up","Skip","Reschedule");
        var count=Number("Parallel downloads",I("parallel"),1,4);var min=Number("Refill queue up to",I("minimum"),0,50);
        var limit=Pick("Limit MB/s · 0 is unlimited",o["bandwidth"].ToString(),"0","2","5","10");
        var tries=Number("Download retries",I("retries"),0,2);
        var guard=Toggle("Pause on battery below 20% or metered data",Option("guard"));
        var session=Toggle("Verify scheduled sign-ins",Option("checkSession"));
        var refresh=Toggle("Hourly analytics refresh",Option("refresh"));
        var cleanup=Toggle("Remove temporary files after 7 days",Option("cleanup"));
        var idle=Toggle("Install verified updates when idle",Option("idle"));
        var channel=Pick("Release channel",o["channel"].ToString(),"Stable","Beta");
        var watch=Input("Watch folder · blank disables",o["watch"].ToString());
        var clipboard=Toggle("Detect copied HTTPS links",Option("clipboard"));
        var content=Column(quiet,Split(start,end),missed,Split(count,min),Text("Refill takes videos from review channels into the manual queue. It never starts the batch.",13),
            Split(limit,tries),guard,session,watch,clipboard,refresh,cleanup,channel,idle);
        if(await Ask("Automation",content))Send("options","",new{quiet=quiet.IsOn,quietStart=Num(start),quietEnd=Num(end),missed=Value(missed),
            parallel=Num(count),minimum=Num(min),guard=guard.IsOn,checkSession=session.IsOn,watch=watch.Text.Trim(),clipboard=clipboard.IsOn,
            refresh=refresh.IsOn,cleanup=cleanup.IsOn,channel=Value(channel),idle=idle.IsOn,bandwidth=int.Parse(Value(limit)),retries=Num(tries)});
    }
    async void Video(){
        var video=data["video"];
        ToggleSwitch Flag(string name,string key)=>Toggle(name,video[key].GetValue<bool>());
        var dur=Pick("Part length (seconds)",video["dur"].ToString(),"30","45","60","90","120","180","240","300");
        var gap=Pick("Gap (minutes)",video["throttle"].ToString(),"0","5","10","15","30","60","120");
        var crop=Flag("Vertical fit","crop");var full=Flag("Keep whole","keep_full");
        var speed=Flag("Speed 1.25×","speed");var dup=Flag("Skip duplicates","dedup");var thumb=Flag("Save thumbnail","thumbnail");
        var norm=Flag("Normalise audio","normalise");
        var layout=Pick("Layout",video["layout_mode"].ToString(),"Fit","Crop");
        var quality=Pick("Quality · lower is better",video["quality"].ToString(),"18","23","28");
        var encoder=Pick("Encoder",video["encoder"].ToString(),"Auto","libx264","h264_nvenc","h264_qsv","h264_amf");
        var more=Column(Split(quality,layout),encoder,Split(thumb,norm),Split(speed,dup));
        more.Visibility=Advanced?Visibility.Visible:Visibility.Collapsed;
        if(await Ask("Video processing",Column(Text("Shorts and TikToks stay whole. Split videos show Part 1/3, Part 2/3 and so on."),Split(crop,full),Split(dur,gap),more)))
            Send("video","",new{dur=Value(dur),throttle=Value(gap),layout_mode=Value(layout),quality=Value(quality),encoder=Value(encoder),
                crop=crop.IsOn,keep_full=full.IsOn,speed=speed.IsOn,dedup=dup.IsOn,normalise=norm.IsOn,thumbnail=thumb.IsOn});
    }
    async void Rule(JsonNode feed){
        var rule=feed["rule"];string V(string key)=>rule[key]?.ToString()??"";
        var review=Toggle("Review first",V("review").Equals("true",StringComparison.OrdinalIgnoreCase));
        var hours=Number("Interval · hours",double.Parse(V("hours")),1,720);
        var target=Pick("Destination",Label(V("platform")),"Process only","YouTube","TikTok","YouTube + TikTok");
        var profile=Pick("Account",V("profile"),"Default","2","3","4","5");
        var include=Input("Include words",V("include"));var exclude=Input("Exclude words",V("exclude"));
        var mode=Pick("Selection",V("mode"),"Newest","Random");var daily=Pick("Daily limit · 0 is unlimited",V("daily"),"0","1","2","4","8");
        var length=Pick("Length",V("length"),"All","Short","Long");var window=Pick("Check hours",V("window"),"Any","6-12","12-18","18-23");
        if(await Ask("Channel rules",Column(Text(feed["url"].ToString()),review,Text("Disabling review permits automatic posting on this schedule."),Split(target,profile),
            hours,Split(mode,daily),Split(length,window),include,exclude)))
            Send("rule",feed["url"].ToString(),new{hours=Num(hours),review=review.IsOn,profile=Value(profile),
                platform=new[]{"none","youtube","tiktok","both"}[target.SelectedIndex],mode=Value(mode),daily=int.Parse(Value(daily)),length=Value(length),
                window=Value(window),include=include.Text,exclude=exclude.Text});
    }
}
