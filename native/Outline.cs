using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;

namespace Studio;

// Icons8 Fluency. See Settings > About and updates for attribution.
internal sealed class Outline : ContentControl
{
    public string Glyph {get; private set;}
    public Outline(string key){
        Width=Height=24;UseLayoutRounding=true;
        IsTabStop=false;
        IsHitTestVisible=false;
        VerticalAlignment=VerticalAlignment.Center;
        HorizontalAlignment=HorizontalAlignment.Center;
        Set(key);
    }
    public void Set(string key){
        if(Glyph==key)return;
        Glyph=key;
        string icon=key switch{
            "\uE700"=>"menu",
            "\uE80F"=>"home",
            "\uE714"=>"video-playlist",
            "\uE968"=>"tv",
            "\uE787"=>"calendar",
            "\uE9D2"=>"combo-chart",
            "\uE81C"=>"time-machine",
            "\uE713"=>"settings",
            "\uE77B"=>"contact-card",
            "\uE721"=>"search",
            "\uE711"=>"delete-sign",
            "\uE740"=>"expand",
            "\uE8A7"=>"collapse",
            "\uE897"=>"help",
            "\uE72B"=>"left",
            "\uE769"=>"pause",
            "\uE768"=>"play",
            "\uE777"=>"restart",
            "\uE790"=>"paint-palette",
            "\uE7F8"=>"windows-11",
            "\uE90F"=>"maintenance",
            "\uE946"=>"info",
            "\uE70F"=>"edit",
            "\uE74D"=>"trash",
            "\uE7F4"=>"desktop",
            "\uE8FD"=>"video-playlist",
            _=>"info"
        };
        var file=System.IO.Path.Combine(System.AppContext.BaseDirectory,"Fluency",icon+".png");
        Content=new Image{Width=24,Height=24,Source=new BitmapImage(new System.Uri(file))};
    }
}
