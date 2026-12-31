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
    async void Play(string src,FrameworkElement thumbnail=null){
        if(thumbnail!=null&&!reduced)
            Microsoft.UI.Xaml.Media.Animation.ConnectedAnimationService.GetForCurrentView().PrepareToAnimate("preview",thumbnail);
        using var player=new MediaPlayer();
        var view=new MediaPlayerElement{Height=270,AreTransportControlsEnabled=true};
        view.SetMediaPlayer(player);
        if(thumbnail!=null&&!reduced)view.Loaded+=(_,_)=>Microsoft.UI.Xaml.Media.Animation.ConnectedAnimationService.GetForCurrentView().GetAnimation("preview")?.TryStart(view);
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
    readonly Dictionary<string,Action> previewUpdates=new();
    void RefreshPreviews(JsonNode old){
        foreach(var pair in previewUpdates)
            if(!JsonNode.DeepEquals(old["images"]?[pair.Key],data["images"]?[pair.Key])||
               !JsonNode.DeepEquals(old["details"]?[pair.Key],data["details"]?[pair.Key]))pair.Value();
    }
    string filterText="",sortBy="Queue order",kind="All";
    string VideoName(string src){
        string title=data["details"]?[src]?["title"]?.ToString();
        if(string.IsNullOrWhiteSpace(title))title=src;
        return (data["edits"]?[src]?["title"]?.ToString()??"{title}").Replace("{title}",title);
    }
    int DurationOf(string src)=>data["details"]?[src]?["seconds"]?.GetValue<int>()??0;
    Grid Preview(string src,int width=132){
        var box=new Grid{Width=width,Height=width*9/16,CornerRadius=new CornerRadius(4)};
        if(Uri.TryCreate(data["images"]?[src]?.ToString(),UriKind.Absolute,out var uri))
            box.Children.Add(new Image{Source=new BitmapImage(uri){DecodePixelWidth=360},Stretch=Stretch.UniformToFill});
        else if(src.StartsWith("http",StringComparison.OrdinalIgnoreCase))box.Visibility=Visibility.Collapsed;
        int seconds=DurationOf(src);
        if(seconds>0){
            var time=Text(TimeSpan.FromSeconds(seconds).ToString(seconds<3600?@"m\:ss":@"h\:mm\:ss"),12,true);
            time.Foreground=new SolidColorBrush(Microsoft.UI.Colors.White);
            box.Children.Add(new Border{Child=time,CornerRadius=new CornerRadius(4),Background=new SolidColorBrush(Microsoft.UI.Colors.Black),
                Padding=new Thickness(5,1,5,1),HorizontalAlignment=HorizontalAlignment.Right,VerticalAlignment=VerticalAlignment.Bottom,Margin=new Thickness(4)});
        }
        if(!src.StartsWith("http",StringComparison.OrdinalIgnoreCase))Hover(box,src);
        return box;
    }
    async void Custom(string src){
        string Read(string key)=>(data["edits"][src]?[key]??data["video"][key]).ToString();
        var dur=Pick("Seconds per part",Read("dur"),"30","45","60","90","120","180","240","300");
        var quality=Pick("Quality · lower is better",Read("quality"),"18","23","28");
        var layout=Pick("Layout",Read("layout_mode"),"Fit","Crop");
        var crop=Toggle("Vertical fit",bool.Parse(Read("crop")));
        var full=Toggle("Keep whole",bool.Parse(Read("keep_full")));
        var normal=Toggle("Normalise audio",bool.Parse(Read("normalise")));
        var reset=Toggle("Use batch defaults instead",false);
        if(await Ask("Processing options",Column(Text(Short(VideoName(src))),Split(dur,quality),layout,Split(crop,full),normal,reset)))
            Send("custom",src,new{reset=reset.IsOn,dur=int.Parse(Value(dur)),quality=int.Parse(Value(quality)),layout_mode=Value(layout),crop=crop.IsOn,keep_full=full.IsOn,normalise=normal.IsOn});
    }
    async void SaveList(){
        var input=Input("Playlist name");
        var sources=selection.ToArray();
        if(!await Ask("Save playlist",Column(input,Text(sources.Length>0?"Only selected videos will be saved.":"Save the entire queue in order."))))return;
        var name=input.Text.Trim();if(name.Length<1||name.Length>64){Notice("Enter a name up to 64 characters long.");return;}
        if(data["playlists"][name]!=null&&!await Ask("Replace playlist?",Text(name),"Replace"))return;
        Send("playlist",name,new{sources});
    }
    void RevealFile(string src){
        if(!File.Exists(src)){Notice("This file is no longer available.");return;}
        System.Diagnostics.Process.Start("explorer.exe","/select,\""+Path.GetFullPath(src)+"\"");
    }
    void MediaList(StackPanel panel){
        var videos=Items("queue").Select(x=>x.ToString()).ToArray();
        selection.IntersectWith(videos);
        var lists=Column();
        foreach(var pair in data["playlists"].AsObject()){
            string name=pair.Key;
            lists.Children.Add(Adaptive(Text($"{name}   ·   {pair.Value.AsArray().Count}"),Row(Btn("Add to queue",()=>Send("loadList",name)),
                Btn("Delete",async()=>{if(await Ask("Delete playlist?",Text(name),"Delete"))Send("forgetList",name);}))));
        }
        if(videos.Length>0)lists.Children.Add(Btn("Save as playlist",SaveList));
        if(lists.Children.Count>0)panel.Children.Add(Fold("Playlists","\uE8FD",lists));
        var bin=Column();
        foreach(var v in Items("removed").Select(x=>x.ToString()).Except(videos))
            bin.Children.Add(Adaptive(Text(Short(v)),Btn("Restore",()=>Send("restore",v))));
        if(bin.Children.Count>0)panel.Children.Add(Fold("Recently removed","\uE74D",bin));
        if(videos.Length==0){panel.Children.Add(Empty("\uE714","Your queue is ready","Add a video link or choose a file to begin."));return;}
        var filter=localSearch=new TextBox{PlaceholderText="Filter videos",Text=filterText,VerticalAlignment=VerticalAlignment.Bottom};
        var order=Pick("Sort view",sortBy,"Queue order","Title","Duration");
        var source=Pick("Source",kind,"All","Links","Files","Pinned");
        panel.Children.Add(Adaptive(filter,source,order));
        var list=new ListView{SelectionMode=ListViewSelectionMode.Extended,IsMultiSelectCheckBoxEnabled=true,MaxHeight=520};
        var counter=Text("",13);
        var bar=Tile(Row(counter,Btn("Edit",()=>Bulk(selection.ToArray())),
            Btn("Remove",()=>Send("delete","",new{sources=selection.ToArray()})),Btn("Clear",()=>list.SelectedItems.Clear())));
        bar.HorizontalAlignment=HorizontalAlignment.Center;bar.VerticalAlignment=VerticalAlignment.Bottom;
        var pins=Items("pins").Select(x=>x.ToString()).ToHashSet();
        bool building=false;
        void Sync(){
            if(building)return;
            selection.Clear();
            foreach(ListViewItem item in list.SelectedItems)selection.Add((string)item.Tag);
            counter.Text=selection.Count+" selected";
            bar.Visibility=selection.Count>0?Visibility.Visible:Visibility.Collapsed;
            list.Padding=new Thickness(0,0,0,selection.Count>0?74:0);
        }
        list.SelectionChanged+=(_,_)=>Sync();
        list.DragItemsCompleted+=(_,_)=>{
            if(list.CanReorderItems)Send("order","",new{sources=list.Items.Cast<ListViewItem>().Select(x=>(string)x.Tag).ToArray()});
        };
        void Populate(){
            building=true;previewUpdates.Clear();list.Items.Clear();
            list.AllowDrop=list.CanDragItems=list.CanReorderItems=!Bool("busy")&&sortBy=="Queue order"&&kind=="All"&&filterText=="";
            var matches=videos.Where(src=>(src+" "+VideoName(src)).Contains(filterText,StringComparison.OrdinalIgnoreCase)&&
                (kind=="All"||kind=="Pinned"&&pins.Contains(src)||kind=="Links"&&src.StartsWith("http")||kind=="Files"&&!src.StartsWith("http")));
            if(sortBy=="Title")matches=matches.OrderBy(VideoName);
            if(sortBy=="Duration")matches=matches.OrderByDescending(DurationOf);
            foreach(string src in matches){
                var preview=Preview(src);
                bool local=!src.StartsWith("http",StringComparison.OrdinalIgnoreCase);
                void Open(){
                    if(local)Play(src,preview);else Send("preview",src);
                }
                var buttons=Row(Btn(local?"Play":"Thumbnail",Open),Btn("Schedule",()=>{calendarSource=src;Go(3);}),Btn("Edit",()=>Bulk(new[]{src})));
                var label=Text((pins.Contains(src)?"Pinned   ·   ":"")+Short(VideoName(src)),14,true);
                var fields=Column(label,buttons);
                if(int.TryParse(S("average"),out int avg)&&avg>0)
                    fields.Children.Add(Text($"Roughly {Math.Ceiling(avg/60d)} min based on recent batches",12));
                var edit=Fold("Post details","\uE70F",new Grid());
                edit.Expanding+=(_,_)=>{
                    if(edit.Content is StackPanel)return;
                    var saved=data["edits"][src];
                    var title=Input("Title",saved?["title"]?.ToString()??"{title}");
                    var desc=Input("Description",saved?["description"]?.ToString()??"");
                    edit.Content=Column(title,desc,Btn("Save",()=>Send("bulk","",new{sources=new[]{src},title=title.Text,description=desc.Text,tags=saved?["tags"]?.ToString()??""})));
                };
                fields.Children.Add(edit);
                var line=Split(preview,fields);line.ColumnDefinitions[0].Width=GridLength.Auto;
                previewUpdates[src]=()=>{
                    line.Children.Remove(preview);
                    preview=Preview(src);
                    line.Children.Add(preview);
                    Reveal(preview);
                    label.Text=(pins.Contains(src)?"Pinned   ·   ":"")+Short(VideoName(src));
                };
                var item=new ListViewItem{Content=line,Tag=src,HorizontalContentAlignment=HorizontalAlignment.Stretch,Padding=new Thickness(6,10,6,10)};
                var menu=new MenuFlyout();
                void Add(string text,Action action){var option=new MenuFlyoutItem{Text=text};option.Click+=(_,_)=>action();menu.Items.Add(option);}
                Add(pins.Contains(src)?"Unpin":"Pin to top",()=>Send("pin",src));
                Add("Move to top",()=>Send("order","",new{sources=new[]{src}.Concat(videos.Where(x=>x!=src)).ToArray()}));
                Add("Processing options",()=>Custom(src));
                Add("Copy source",()=>Copy(src));Add("Share…",()=>Share(src));
                if(local)Add("Show in Explorer",()=>RevealFile(src));
                Add("Remove",()=>Send("delete","",new{sources=new[]{src}}));
                item.ContextFlyout=menu;list.Items.Add(item);
                if(selection.Contains(src))list.SelectedItems.Add(item);
            }
            building=false;Sync();
        }
        filter.TextChanged+=(_,_)=>{filterText=filter.Text;Populate();};
        order.SelectionChanged+=(_,_)=>{sortBy=order.SelectedItem.ToString();Populate();};
        source.SelectionChanged+=(_,_)=>{kind=source.SelectedItem.ToString();Populate();};
        Populate();
        panel.Children.Add(Row(Btn("Select all",()=>list.SelectAll()),Text("Drag in queue order to change the batch. Pinned items stay first.",13)));
        var surface=new Grid();surface.Children.Add(list);surface.Children.Add(bar);panel.Children.Add(surface);
    }
}
