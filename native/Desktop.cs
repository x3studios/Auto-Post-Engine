using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Text.Json.Nodes;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Input;
using Microsoft.UI.Windowing;
using Microsoft.Win32;
using Windows.Graphics;
using Windows.System;
using Windows.ApplicationModel.DataTransfer;
using Windows.Security.Credentials.UI;

namespace Studio;

internal sealed partial class Shell
{
    delegate void DesktopCallback(int code);
    DesktopCallback desktopCallback;
    const string Library="DesktopExtras.dll";
    [DllImport(Library)] internal static extern void SetIdentity();
    [DllImport(Library)] static extern void SetMiniMode(bool enabled);
    [DllImport(Library)] static extern void MinimumSize(IntPtr window,out int width,out int height);
    [DllImport(Library)] static extern bool HasTray();
    [DllImport(Library)] static extern void ConnectDesktop(IntPtr window,DesktopCallback callback);
    [DllImport(Library)] static extern int JumpTasks();
    [DllImport(Library)] static extern void TaskButtons(IntPtr window,int state);
    [DllImport(Library)] static extern bool Hotkey(IntPtr window,bool on);
    [DllImport(Library)] static extern void Efficiency(bool idle);
    IntPtr Handle=>WinRT.Interop.WindowNative.GetWindowHandle(this);
    JsonObject preferences=new();
    bool On(string key)=>preferences[key]?.ToString()=="true";
    string Pref(string key,string fallback="")=>preferences[key]?.ToString()??fallback;
    void Save(string key,string value){
        if(smoke)return;
        preferences[key]=value;
        try{
            var file=Path.Combine(root,"workspace.json");
            File.WriteAllText(file+".tmp",preferences.ToJsonString());
            File.Move(file+".tmp",file,true);
        }catch(Exception){Notice("Unable to save workspace preferences.");}
    }
    void RememberWindow(){
        if(mini||smoke||AppWindow.Presenter is not OverlappedPresenter p||p.State==OverlappedPresenterState.Minimized)return;
        Save("max",p.State==OverlappedPresenterState.Maximized?"true":"false");
        if(p.State==OverlappedPresenterState.Restored)
            Save("bounds",string.Join(",",AppWindow.Position.X,AppWindow.Position.Y,AppWindow.Size.Width,AppWindow.Size.Height));
    }
    async Task<bool> Verify(){
        try{
            return await UserConsentVerifier.CheckAvailabilityAsync()==UserConsentVerifierAvailability.Available &&
                await UserConsentVerifierInterop.RequestVerificationForWindowAsync(Handle,"Unlock Auto Post Engine")==UserConsentVerificationResult.Verified;
        }catch(Exception){return false;}
    }
    async void StartDesktop(){
        Directory.CreateDirectory(root);
        if(!smoke){
            try{preferences=JsonNode.Parse(File.ReadAllText(Path.Combine(root,"workspace.json"))).AsObject();}catch(Exception){}
            try{
                var r=Pref("bounds").Split(',').Select(int.Parse).ToArray();
                var area=DisplayArea.GetFromRect(new RectInt32(r[0],r[1],r[2],r[3]),DisplayAreaFallback.Nearest).WorkArea;
                MinimumSize(Handle,out int minWidth,out int minHeight);
                int w=Math.Min(area.Width,Math.Max(minWidth,r[2])),h=Math.Min(area.Height,Math.Max(minHeight,r[3]));
                AppWindow.MoveAndResize(new RectInt32(Math.Clamp(r[0],area.X,area.X+area.Width-w),Math.Clamp(r[1],area.Y,area.Y+area.Height-h),w,h));
            }catch(Exception){}
            if(On("max"))(AppWindow.Presenter as OverlappedPresenter)?.Maximize();
            if(On("hello")){
                nav.Visibility=chrome.TitleRow.Visibility=Visibility.Collapsed;
                Activate();
                if(!await Verify()){Close();return;}
                nav.Visibility=chrome.TitleRow.Visibility=Visibility.Visible;
            }
        }
        desktopCallback=code=>DispatcherQueue.TryEnqueue(()=>{
            if(code==3){
                if(data!=null&&Bool("busy")){ShowHome();Notice("Stop the batch before exiting.");}
                else Quit();
            }
            else if(code==0)ShowHome();
            else if(data!=null&&Bool("busy"))Send(code==1?"pause":"stop");
        });
        ConnectDesktop(Handle,desktopCallback);
        MinimumSize(Handle,out int requiredWidth,out int requiredHeight);
        if(AppWindow.Presenter is OverlappedPresenter normal&&normal.State==OverlappedPresenterState.Restored)
            AppWindow.Resize(new SizeInt32(Math.Max(requiredWidth,AppWindow.Size.Width),Math.Max(requiredHeight,AppWindow.Size.Height)));
        if(smoke){
            TaskButtons(Handle,1);TaskButtons(Handle,2);TaskButtons(Handle,0);
            Hotkey(Handle,false);Efficiency(false);
        }else{
            if(On("hot")&&!Hotkey(Handle,true))Notice("Ctrl+Alt+P is already in use.");
            _=Task.Run(()=>JumpTasks());
        }
        BindKeys();
        StartEngine();
    }
    const string Verb=@"Software\Classes\SystemFileAssociations\video\shell\AutoPostEngine";
    void Explorer(bool on){
        if(!on){Registry.CurrentUser.DeleteSubKeyTree(Verb,false);return;}
        using var key=Registry.CurrentUser.CreateSubKey(Verb);
        key.SetValue("","Add to Auto Post Engine");
        key.SetValue("Icon",Environment.ProcessPath);
        using var command=key.CreateSubKey("command");
        command.SetValue("",$"\"{Environment.ProcessPath}\" --add \"%1\"");
    }
    internal static void Forward(){
        var directory=Path.Combine(Home,".studio");
        Directory.CreateDirectory(directory);
        var file=Path.Combine(directory,Guid.NewGuid().ToString("N"));
        File.WriteAllLines(file,Environment.GetCommandLineArgs().Skip(1));
        File.Move(file,file+".launch");
    }
    void Launch(string[] args){
        if(mini)Mini();
        ShowHome();
        if(args.Length!=2)return;
        int i=Array.IndexOf(names,args[1]);
        if(args[0]=="--page"&&i>=0)Go(i);
        if(args[0]=="--add"&&Path.IsPathFullyQualified(args[1])&&!args[1].StartsWith(@"\\")&&File.Exists(args[1])){
            Go(1);Send("drop","",new{sources=new[]{args[1]}});
        }
    }
    void Inbox(){
        foreach(var path in Directory.GetFiles(root,"*.launch")){
            var args=File.ReadAllLines(path);
            File.Delete(path);Launch(args);
        }
    }
    bool throttled;
    void DesktopState(){
        TaskButtons(Handle,!Bool("busy")?0:Bool("paused")?2:1);
        bool idle=On("eco")&&!Bool("busy")&&!AppWindow.IsVisible;
        if(idle!=throttled){Efficiency(idle);throttled=idle;}
    }

    readonly Stack<int> back=new(),forward=new();
    bool replay;
    int direction;
    TextBox localSearch;
    void Travel(bool previous){
        var from=previous?back:forward;
        if(dialog||from.Count==0||data==null||mini)return;
        (previous?forward:back).Push(Array.IndexOf(names,page));
        replay=true;direction=previous?-1:1;
        try{Go(from.Pop());}finally{replay=false;direction=0;}
    }
    void BindKeys(){
        chrome.Root.KeyboardAcceleratorPlacementMode=KeyboardAcceleratorPlacementMode.Hidden;
        void Bind(VirtualKey key,VirtualKeyModifiers mods,Action action){
            var k=new KeyboardAccelerator{Key=key,Modifiers=mods};
            k.Invoked+=(_,e)=>{if(!dialog&&data!=null&&!mini){action();e.Handled=true;}};
            chrome.Root.KeyboardAccelerators.Add(k);
        }
        Bind(VirtualKey.K,VirtualKeyModifiers.Control,()=>Search(true));
        Bind(VirtualKey.F,VirtualKeyModifiers.Control,()=>{
            if(localSearch==null)Search(true);
            else{localSearch.StartBringIntoView();localSearch.Focus(FocusState.Keyboard);localSearch.SelectAll();}
        });
        Bind(VirtualKey.Left,VirtualKeyModifiers.Menu,()=>Travel(true));
        Bind(VirtualKey.Right,VirtualKeyModifiers.Menu,()=>Travel(false));
        chrome.Root.PointerPressed+=(_,e)=>{
            var props=e.GetCurrentPoint(null).Properties;
            if(props.IsXButton1Pressed||props.IsXButton2Pressed){Travel(props.IsXButton1Pressed);e.Handled=true;}
        };
    }

    [ComImport,Guid("3A3DCD6C-3EAB-43DC-BCDE-45671CE800C8"),InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IShareWindow{
        IntPtr GetForWindow(IntPtr hwnd,ref Guid iid);
        void ShowShareUIForWindow(IntPtr hwnd);
    }
    DataTransferManager shareManager;
    string shareSource;
    void Share(string src){
        try{
            var api=DataTransferManager.As<IShareWindow>();
            if(shareManager==null){
                var id=new Guid("a5caee9b-8708-49d1-8d36-67d25a8da00c");
                var ptr=api.GetForWindow(Handle,ref id);
                try{shareManager=WinRT.MarshalInterface<DataTransferManager>.FromAbi(ptr);}
                finally{Marshal.Release(ptr);}
                shareManager.DataRequested+=async(_,e)=>{
                    var deferral=e.Request.GetDeferral();
                    try{
                        var source=shareSource;
                        e.Request.Data.Properties.Title="Auto Post Engine";
                        if(File.Exists(source))e.Request.Data.SetStorageItems(new[]{await Windows.Storage.StorageFile.GetFileFromPathAsync(source)});
                        else if(Uri.TryCreate(source,UriKind.Absolute,out var uri)&&(uri.Scheme=="https"||uri.Scheme=="http"))e.Request.Data.SetWebLink(uri);
                        else e.Request.FailWithDisplayText("Video unavailable");
                    }catch(Exception){e.Request.FailWithDisplayText("Could not share this video.");}
                    finally{deferral.Complete();}
                };
            }
            shareSource=src;
            api.ShowShareUIForWindow(Handle);
        }catch(Exception){Notice("Windows sharing is unavailable. Use Copy source instead.");}
    }
}
