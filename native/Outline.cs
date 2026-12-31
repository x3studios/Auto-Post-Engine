using System;
using System.IO;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media.Imaging;

namespace Studio;

// Local Icons8 assets. Windows retains the original glyphs in high contrast.
internal sealed class Outline : ContentControl
{
    public string Glyph {get; private set;}
    public Outline(string key,double size=24){
        Width=Height=size;
        HorizontalContentAlignment=HorizontalAlignment.Stretch;
        VerticalContentAlignment=VerticalAlignment.Stretch;
        UseLayoutRounding=true;
        IsTabStop=IsHitTestVisible=false;
        VerticalAlignment=VerticalAlignment.Center;
        HorizontalAlignment=HorizontalAlignment.Center;
        Set(key);
    }
    public static Uri Asset(string key){
        string icon=key switch{
            "\uE77B"=>"Nav/profile",
            "\uE80F"=>"Nav/dashboard",
            "\uE714"=>"Nav/queue",
            "\uE968"=>"Nav/channels",
            "\uE787"=>"Nav/calendar",
            "\uE9D2"=>"Nav/analytics",
            "\uE81C"=>"Nav/history",
            "\uE713"=>"Nav/settings",
            "\uE700"=>"menu",
            "\uE721"=>"search",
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
            "\uE8FD"=>"list",
            "\uE73E"=>"ok",
            "\uE7BA"=>"error",
            "\uE9F9"=>"info",
            _=>"info"
        };
        return new Uri(Path.Combine(AppContext.BaseDirectory,"Fluency",icon+".png"));
    }
    static readonly Windows.UI.ViewManagement.AccessibilitySettings accessibility=new();
    public void Set(string key){
        if(Glyph==key)return;
        Glyph=key;
        var uri=Asset(key);
        if(accessibility.HighContrast||!File.Exists(uri.LocalPath)){
            Content=new FontIcon{Glyph=key,FontSize=18};
            return;
        }
        Content=new Image{Source=new BitmapImage(uri)};
    }
}
