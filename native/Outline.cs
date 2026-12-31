using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Data;
using Microsoft.UI.Xaml.Markup;
using Microsoft.UI.Xaml.Shapes;

namespace Studio;

// Paths are fixed app resources. The glyph key is never interpolated into markup.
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
        var data=key switch{
            "\uE700"=>"M4 6H20 M4 12H20 M4 18H20",
            "\uE80F"=>"M3 10L12 3L21 10V20H15V14H9V20H3Z",
            "\uE714"=>"M3 5H21V19H3Z M10 9L15 12L10 15Z",
            "\uE968"=>"M9 6Q3 12 9 18 M6 3Q-3 12 6 21 M15 6Q21 12 15 18 M18 3Q27 12 18 21 M12 11A1 1 0 1 0 12 13A1 1 0 1 0 12 11",
            "\uE787"=>"M3 5H21V21H3Z M3 10H21 M8 3V7 M16 3V7 M8 15H10 M14 15H16",
            "\uE9D2"=>"M4 20H21 M6 16V11 M12 16V4 M18 16V8",
            "\uE81C"=>"M3 5V10H8 M3 10A9 9 0 1 1 5 18 M12 7V12L16 14",
            "\uE713"=>"M3 7H8 M12 7H21 M3 17H12 M16 17H21 M8 5H12V9H8Z M12 15H16V19H12Z",
            "\uE77B"=>"M8 7A4 4 0 1 0 16 7A4 4 0 1 0 8 7 M4 21C4 12 20 12 20 21",
            "\uE721"=>"M3 10A7 7 0 1 0 17 10A7 7 0 1 0 3 10 M15 15L21 21",
            "\uE711"=>"M6 6L18 18 M6 18L18 6",
            "\uE740"=>"M4 10V4H10 M14 4H20V10 M20 14V20H14 M10 20H4V14",
            "\uE8A7"=>"M3 4H21V20H3Z M11 11H18V17H11Z",
            "\uE897"=>"M3 12A9 9 0 1 0 21 12A9 9 0 1 0 3 12 M9 9C9 5 16 6 15 10Q15 11 12 13V14 M12 17V17.3",
            "\uE777"=>"M4 5V10H9 M4 10A8 8 0 1 1 6 18",
            "\uE790"=>"M4 18L16 4L20 8L6 21H3Z M13 8L17 12",
            "\uE7F8" or "\uE7F4"=>"M3 4H21V17H3Z M12 17V21 M8 21H16",
            "\uE90F"=>"M3 12H7L10 4L14 20L17 12H21",
            "\uE946"=>"M3 12A9 9 0 1 0 21 12A9 9 0 1 0 3 12 M12 11V17 M12 7V7.4",
            "\uE768"=>"M6 4L20 12L6 20Z",
            "\uE769"=>"M8 5V19 M16 5V19",
            "\uE7BA"=>"M12 3L22 20H2Z M12 9V14 M12 17V17.3",
            "\uE8FD"=>"M4 6H20 M4 12H20 M4 18H13 M17 15L21 18L17 21Z",
            "\uE74D"=>"M3 6H21 M9 6V3H15V6 M6 6L7 21H17L18 6 M10 10V17 M14 10V17",
            "\uE70F"=>"M4 16L17 3L21 7L8 20L3 21Z M14 6L18 10",
            "\uE9F9"=>"M3 6H21V20H3Z M3 6L9 12H15L21 6",
            "\uE72B"=>"M11 5L4 12L11 19 M4 12H21",
            _=>"M4 12L10 18L20 6"
        };
        var path=(Path)XamlReader.Load("<Path xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' Width='24' Height='24' Stretch='None' StrokeThickness='1.25' StrokeLineJoin='Round' StrokeStartLineCap='Round' StrokeEndLineCap='Round' Data='"+data+"'/>");
        path.SetBinding(Shape.StrokeProperty,new Binding{Source=this,Path=new PropertyPath("Foreground")});
        Content=path;
    }
}
