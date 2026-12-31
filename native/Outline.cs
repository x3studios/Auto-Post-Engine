using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;

namespace Studio;

// WinUI selects the system symbol font, including the Windows 10 fallback.
internal sealed class Outline : ContentControl
{
    public string Glyph {get; private set;}
    public Outline(string key,Brush tint=null){
        if(tint!=null)Foreground=tint;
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
        Content=new FontIcon{Glyph=key,FontSize=18,Width=24,Height=24};
    }
}
