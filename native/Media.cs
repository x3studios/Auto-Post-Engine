using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Collections.Generic;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Storage.Pickers;
using Windows.Media.Core;
using Windows.Media.Playback;

namespace Studio;
internal sealed partial class Shell
{
    readonly HashSet<string> selection=new();
    async void Files(){
        var picker=new FileOpenPicker();
        foreach(var ext in new[]{".mp4",".mov",".mkv",".webm",".avi",".m4v",".ts",".flv"})picker.FileTypeFilter.Add(ext);
        WinRT.Interop.InitializeWithWindow.Initialize(picker,WinRT.Interop.WindowNative.GetWindowHandle(this));
        var files=await picker.PickMultipleFilesAsync();
        if(files.Count>0)Send("drop","",new{sources=files.Select(f=>f.Path).ToArray()});
    }
    async void Play(string src){
        using var player=new MediaPlayer();
        var view=new MediaPlayerElement{Height=270,AreTransportControlsEnabled=true};
        view.SetMediaPlayer(player);
        try{
            player.Source=MediaSource.CreateFromUri(new Uri(src));
            player.Play();
            await Ask("Preview",Column(view,Text(Path.GetFileName(src))),"","Close");
        }finally{view.SetMediaPlayer(null);}
    }
    void Hover(Grid panel,string src){
        MediaPlayer player=null;
        var view=new MediaPlayerElement{Visibility=Visibility.Collapsed,AreTransportControlsEnabled=false};
        panel.Children.Add(view);
        void Clear(){
            if(player==null)return;
            view.Visibility=Visibility.Collapsed;
            view.SetMediaPlayer(null);player.Dispose();player=null;
        }
        panel.PointerEntered+=(_,_)=>{
            if(player!=null||!File.Exists(src))return;
            player=new MediaPlayer{IsMuted=true,IsLoopingEnabled=true};
            view.SetMediaPlayer(player);
            player.Source=MediaSource.CreateFromUri(new Uri(src));view.Visibility=Visibility.Visible;
            player.Play();
        };
        panel.PointerExited+=(_,_)=>Clear();panel.Unloaded+=(_,_)=>Clear();
    }
    async void Bulk(string[] sources){
        if(sources.Length==0){Notice("Select at least one video.");return;}
        string path=Path.Combine(root,"metadata-draft.json");
        var first=data["edits"][sources[0]];
        bool restored=false;
        if(File.Exists(path)){
            var saved=JsonNode.Parse(File.ReadAllText(path));
            if(saved["sources"].AsArray().Select(x=>x.ToString()).SequenceEqual(sources)){first=saved;restored=true;}
        }
        var title=Input("Title · use {title} for each original",first?["title"]?.ToString()??"{title}");
        var desc=Input("YouTube description · {part} includes the part number",first?["description"]?.ToString()??"");
        var tags=Input("Hashtags",first?["tags"]?.ToString()??"");
        var label=Text(restored?"Local draft restored":"Changes apply only to the selected videos.",13);
        object Details()=>new{sources,title=title.Text,description=desc.Text,tags=tags.Text};
        foreach(var control in new[]{title,desc,tags})control.TextChanged+=(_,_)=>{
            label.Text="Unsaved changes · local draft";
            try{File.WriteAllText(path,JsonSerializer.Serialize(Details()));}catch(IOException){label.Text="Draft could not be saved.";}
        };
        if(await Ask($"Edit {sources.Length} video(s)",Column(label,title,desc,tags),"Apply","Keep draft")){
            Send("bulk","",Details());File.Delete(path);
        }
    }
    void MediaList(StackPanel panel){
        var videos=Items("queue").Select(x=>x.ToString()).ToArray();
        if(videos.Length==0){panel.Children.Add(Empty("\uE714","Your queue is ready","Add a video link or choose a file to begin."));return;}
        selection.IntersectWith(videos);
        var list=new ListView{SelectionMode=ListViewSelectionMode.Extended,IsMultiSelectCheckBoxEnabled=true,MaxHeight=520};
        var counter=Text("",13);
        foreach(string src in videos){
            string image=data["images"][src]?.ToString();
            var preview=new Grid{Height=78,Width=132};
            preview.Children.Add(new FontIcon{Glyph="\uE714"});
            if(Uri.TryCreate(image,UriKind.Absolute,out var uri))
                preview.Children.Add(new Image{Source=new BitmapImage(uri){DecodePixelWidth=320},Stretch=Stretch.Uniform});
            bool local=!src.StartsWith("http",StringComparison.OrdinalIgnoreCase);
            if(local)Hover(preview,src);
            var buttons=Row(Btn(local?"Play":"Thumbnail",()=>{if(local)Play(src);else Send("preview",src);}),
                Btn("Schedule",()=>{calendarSource=src;Go(3);}),Btn("Edit",()=>Bulk(new[]{src})));
            var line=Split(preview,Column(Text(Short(src)),buttons));
            line.ColumnDefinitions[0].Width=GridLength.Auto;
            var item=new ListViewItem{Content=line,Tag=src,HorizontalContentAlignment=HorizontalAlignment.Stretch,Padding=new Thickness(6,10,6,10)};
            var menu=new MenuFlyout();
            foreach(var pair in new[]{("Copy source","copy"),("Move to top","top"),("Remove","delete")}){
                var option=new MenuFlyoutItem{Text=pair.Item1};
                option.Click+=(_,_)=>{if(pair.Item2=="copy")Copy(src);else if(pair.Item2=="delete")Send("delete","",new{sources=new[]{src}});else Send("top",src);};
                menu.Items.Add(option);
            }
            item.ContextFlyout=menu;list.Items.Add(item);
            if(selection.Contains(src))list.SelectedItems.Add(item);
        }
        void Sync(){
            selection.Clear();
            foreach(ListViewItem item in list.SelectedItems)selection.Add((string)item.Tag);
            counter.Text=selection.Count+" selected";
        }
        list.SelectionChanged+=(_,_)=>Sync();Sync();
        panel.Children.Add(Row(Btn("Select all",()=>list.SelectAll()),Btn("Edit selected",()=>Bulk(selection.ToArray())),
            Btn("Remove selected",()=>{if(selection.Count>0) Send("delete","",new{sources=selection.ToArray()});}),counter));
        panel.Children.Add(list);
    }
}
