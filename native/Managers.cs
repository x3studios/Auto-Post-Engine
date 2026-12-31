using System;
using System.Linq;
using System.Text.Json.Nodes;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Pickers;

namespace Studio;

internal sealed partial class Shell
{
    static MenuFlyout Actions(params (string title, Action run)[] entries){
        var menu=new MenuFlyout();
        foreach(var (title,run) in entries){
            var item=new MenuFlyoutItem{Text=title};
            item.Click+=(_,_)=>run();
            menu.Items.Add(item);
        }
        return menu;
    }

    string UserName(string key){
        string value=data["identities"]?[key]?["name"]?.ToString();
        return string.IsNullOrWhiteSpace(value)?Label(key.Split('·')[0].Trim()):value;
    }
    PersonPicture Portrait(string key){
        var image=new PersonPicture{Width=40,Height=40,DisplayName=UserName(key)};
        if(Uri.TryCreate(data["identities"]?[key]?["avatar"]?.ToString(),UriKind.Absolute,out var uri)
            && (uri.Scheme=="https" || uri.IsFile && !uri.IsUnc)){
            try{image.ProfilePicture=new BitmapImage(uri){DecodePixelWidth=96};}catch(Exception){}
        }
        return image;
    }
    void FillAccounts(StackPanel list){
        list.Children.Clear();
        foreach(var pair in data["accounts"].AsObject()){
            var key=pair.Key;
            var name=Input("Display name or username",UserName(key));
            name.MaxLength=80;
            string photo="";
            var pick=Btn("Choose picture",async ()=>{
                try{
                    var picker=new FileOpenPicker();
                    foreach(var ext in new[]{".jpg",".jpeg",".png"})picker.FileTypeFilter.Add(ext);
                    WinRT.Interop.InitializeWithWindow.Initialize(picker,Handle);
                    var file=await picker.PickSingleFileAsync();
                    if(file!=null){photo=file.Path;name.PlaceholderText=file.Name;name.Header="Display name · "+Short(file.Name);}
                }catch(Exception){name.Header="Picture unavailable. Try a local PNG or JPG.";}
            });
            var editor=Column(name,Row(pick,Btn("Save profile",()=>Send("identity",key,new{name=name.Text,photo}))));
            editor.Visibility=Visibility.Collapsed;
            var confirm=Column(Text("Clear this service’s local browser data for this slot across all browsers? Scheduled posts may need sign-in again.",13));
            confirm.Visibility=Visibility.Collapsed;
            confirm.Children.Add(Row(Btn("Sign out here",()=>Send("signOut",key)),Btn("Keep account",()=>confirm.Visibility=Visibility.Collapsed)));
            void Edit(){confirm.Visibility=Visibility.Collapsed;editor.Visibility=editor.Visibility==Visibility.Visible?Visibility.Collapsed:Visibility.Visible;}
            void Disconnect(){editor.Visibility=Visibility.Collapsed;confirm.Visibility=Visibility.Visible;}
            var line=Split(Portrait(key),Column(Text(UserName(key),15,true),Text(key,13),Text("Connected · Last verified "+pair.Value,13)));
            line.ColumnDefinitions[0].Width=GridLength.Auto;
            var card=Tile(Column(line,Row(Btn("Edit",Edit),Btn("Sign out",Disconnect)),editor,confirm));
            card.ContextFlyout=Actions(("Edit profile",Edit),("Copy username",()=>Copy(UserName(key))),("Sign out…",Disconnect));
            list.Children.Add(card);
        }
        if(list.Children.Count==0)list.Children.Add(Text("No connected accounts.",13));
    }

    StackPanel downloads;
    void ShowTransfers(){
        if(downloads==null || page!="Queue")return;
        downloads.Children.Clear();
        var rows=Items("transfers");
        if(rows.Count==0){downloads.Visibility=Visibility.Collapsed;return;}
        downloads.Visibility=Visibility.Visible;
        downloads.Children.Add(Text("Downloads",18,true));
        foreach(var row in rows){
            var src=row["source"].ToString();
            var state=row["status"].ToString();
            bool paused=row["paused"].GetValue<bool>();
            bool active=state=="Downloading" || state=="Connecting";
            if(state=="Downloaded" && downloads.Children.Count>5)continue;
            var progress=new ProgressBar{Value=row["percent"].GetValue<double>(),Maximum=100,Height=5};
            string detail=row["detail"].ToString();
            var body=Column(Text(Short(VideoName(src)),14,true),progress,
                Text(active&&(paused||Bool("paused"))?"Paused":detail.Length>0?detail:state,13));
            var menu=Actions(("Copy source",()=>Copy(src)));
            if(active){
                void ToggleTransfer()=>Send("transferPause",src,new{paused=!paused});
                var caption=paused?"Resume":"Pause";
                body.Children.Add(Btn(caption,ToggleTransfer));
                menu=Actions((caption,ToggleTransfer),("Copy source",()=>Copy(src)));
            }else if((state=="Failed"||state=="Cancelled")&&!Bool("busy")&&Items("queue").Any(q=>q.ToString()==src)){
                async void Retry(){
                    string target=S("target"),slot=S("profile");
                    if(await Ask("Retry this video?",Text(Short(src)+"\nThis restarts processing for this video only. Destination · "+Label(target)+" · Slot "+slot),"Retry"))
                        Send("retryDownload",target,new{profile=slot,source=src});
                }
                body.Children.Add(Btn("Retry…",Retry));
                menu=Actions(("Retry…",Retry),("Copy source",()=>Copy(src)));
            }
            var tile=Tile(body);tile.ContextFlyout=menu;downloads.Children.Add(tile);
        }
    }
}
