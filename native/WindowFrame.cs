using System;
using System.IO;
using Microsoft.UI;
using Microsoft.UI.Windowing;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Xaml.Media.Imaging;
using Windows.Graphics;

namespace Studio;

// Shared non-client layout. Only the left side is draggable. Commands and native
// caption buttons have their own hit targets, including after per-monitor DPI changes.
internal sealed class WindowFrame
{
    public readonly Grid Root=new();
    public readonly Grid Surface=new();
    public readonly StackPanel Commands=new(){Orientation=Orientation.Horizontal,
        Spacing=2,VerticalAlignment=VerticalAlignment.Center};
    readonly Window window;
    readonly Grid top=new(){Height=48,ColumnSpacing=6};
    readonly TextBlock label=new(){FontSize=13,VerticalAlignment=VerticalAlignment.Center,
        TextTrimming=TextTrimming.CharacterEllipsis,TextWrapping=TextWrapping.NoWrap};
    readonly bool custom=AppWindowTitleBar.IsCustomizationSupported();
    public double Scale=>Root.XamlRoot?.RasterizationScale??1.0;
    public WindowFrame(Window owner,string title,ElementTheme theme)
    {
        window=owner;
        window.Title=label.Text=title;
        window.AppWindow.SetIcon(Path.Combine(AppContext.BaseDirectory,"app.ico"));
        Root.RequestedTheme=theme;
        if(Microsoft.UI.Composition.SystemBackdrops.DesktopAcrylicController.IsSupported())
            window.SystemBackdrop=new DesktopAcrylicBackdrop();
        else if(Microsoft.UI.Composition.SystemBackdrops.MicaController.IsSupported())
            window.SystemBackdrop=new MicaBackdrop();
        else Root.Style=Style("WindowSurface");
        Root.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
        Root.RowDefinitions.Add(new RowDefinition());
        var drag=new Grid{ColumnSpacing=12,Background=new SolidColorBrush(Colors.Transparent)};
        var icon=new Image{Width=20,Height=20,Source=new BitmapImage(new Uri(Path.Combine(AppContext.BaseDirectory,"icon.png")))};
        drag.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
        drag.ColumnDefinitions.Add(new ColumnDefinition());
        drag.Children.Add(icon);Grid.SetColumn(label,1);drag.Children.Add(label);
        top.ColumnDefinitions.Add(new ColumnDefinition());
        top.ColumnDefinitions.Add(new ColumnDefinition{Width=GridLength.Auto});
        top.Children.Add(drag);Grid.SetColumn(Commands,1);top.Children.Add(Commands);
        Root.Children.Add(top);Grid.SetRow(Surface,1);Root.Children.Add(Surface);
        window.Content=Root;
        if(custom){
            window.ExtendsContentIntoTitleBar=true;
            window.SetTitleBar(drag);
            var bar=window.AppWindow.TitleBar;
            bar.PreferredHeightOption=TitleBarHeightOption.Tall;
            bar.ButtonBackgroundColor=bar.ButtonInactiveBackgroundColor=Colors.Transparent;
            Root.ActualThemeChanged+=(_,_)=>ColorsForTheme();
            ColorsForTheme();
        }else drag.Visibility=Visibility.Collapsed;
        Root.Loaded+=(_,_)=>{Layout();Root.XamlRoot.Changed+=(_,_)=>Layout();};
        Layout();
    }
    public static Style Style(string key)=>(Style)Application.Current.Resources[key];
    void ColorsForTheme(){
        var bar=window.AppWindow.TitleBar;
        bool dark=Root.ActualTheme==ElementTheme.Dark;
        bar.ButtonForegroundColor=dark?Colors.White:Colors.Black;
        bar.ButtonInactiveForegroundColor=dark?Colors.LightGray:Colors.DimGray;
    }
    void Layout(){
        var bar=window.AppWindow.TitleBar;
        double right=custom?(bar.RightInset>0?bar.RightInset/Scale:138):0;
        top.Padding=new Thickness(16,0,right+8,0);
        if(custom)top.Height=bar.Height>0?Math.Max(48,bar.Height/Scale):48;
    }
    public void Size(double width,double height,bool center=false){
        var area=DisplayArea.GetFromWindowId(window.AppWindow.Id,DisplayAreaFallback.Primary).WorkArea;
        int w=Math.Min(area.Width,(int)Math.Round(width*Scale));
        int h=Math.Min(area.Height,(int)Math.Round(height*Scale));
        if(center)window.AppWindow.MoveAndResize(new RectInt32(area.X+(area.Width-w)/2,area.Y+(area.Height-h)/2,w,h));
        else window.AppWindow.Resize(new SizeInt32(w,h));
    }
    public static Button IconButton(string glyph,string name,Action action){
        var b=new Button{Content=new Outline(glyph),Style=Style("ChromeButton"),
            Width=44,Height=44,Padding=new Thickness(0),VerticalAlignment=VerticalAlignment.Center};
        ToolTipService.SetToolTip(b,name);
        Microsoft.UI.Xaml.Automation.AutomationProperties.SetName(b,name);
        b.Click+=(_,_)=>action();
        return b;
    }
}
