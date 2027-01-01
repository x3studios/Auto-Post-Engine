#define _WIN32_WINNT 0x0A00
// Per-window shell integration, built for the same x64 architecture as WinUI.
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <commctrl.h>
#include <shellapi.h>
#include <shobjidl.h>
#include <objectarray.h>
#include <initguid.h>
#include <propkey.h>
#include <propvarutil.h>
#include <wrl/client.h>
#include <string>
using Microsoft::WRL::ComPtr;
#pragma comment(lib,"shell32.lib")
#pragma comment(lib,"user32.lib")
#pragma comment(lib,"gdi32.lib")
#pragma comment(lib,"ole32.lib")
#pragma comment(lib,"propsys.lib")
#pragma comment(lib,"comctl32.lib")
#pragma comment(lib,"uuid.lib")

using Callback=void(__stdcall*)(int);
static UINT taskReady;
static constexpr int hot=749;
static constexpr wchar_t appId[]=L"x3studios.AutoPostEngine.Desktop";

static HICON thumbIcon(int i){
    HDC screen=GetDC(nullptr);
    HDC dc=CreateCompatibleDC(screen);
    BITMAPINFO info={};
    info.bmiHeader={sizeof(BITMAPINFOHEADER),32,-32,1,32,BI_RGB};
    DWORD *bits=nullptr;
    auto bm=CreateDIBSection(dc,&info,DIB_RGB_COLORS,reinterpret_cast<void**>(&bits),nullptr,0);
    if(!bm){DeleteDC(dc);ReleaseDC(nullptr,screen);return nullptr;}
    auto old=SelectObject(dc,bm);
    for(int y=0;y<32;y++)for(int x=0;x<32;x++){
        bool mark=i==0?(x>=9 && x<25 && abs(y-16)*2<=25-x):
                  i==1?((x>=8&&x<14)||(x>=18&&x<24))&&y>=7&&y<25:
                  x>=8&&x<24&&y>=8&&y<24;
        bits[y*32+x]=mark?0xffffffff:((x-16)*(x-16)+(y-16)*(y-16)<225?0xff1561a8:0);
    }
    SelectObject(dc,old);
    HBITMAP mask=CreateBitmap(32,32,1,1,nullptr);
    ICONINFO ii={TRUE,0,0,mask,bm};
    auto icon=CreateIconIndirect(&ii);
    DeleteObject(mask);DeleteObject(bm);DeleteDC(dc);ReleaseDC(nullptr,screen);
    return icon;
}
static bool added;
static int lastState=-1;
extern "C" __declspec(dllexport) void TaskButtons(HWND hwnd,int state){
    if(added && state==lastState)return;
    ComPtr<ITaskbarList3> list;
    if(FAILED(CoCreateInstance(CLSID_TaskbarList,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&list)))||FAILED(list->HrInit()))return;
    THUMBBUTTON buttons[2]={};
    for(int n=0;n<2;n++){
        auto& b=buttons[n];b.dwMask=THB_ICON|THB_TOOLTIP|THB_FLAGS;
        b.iId=501+n;
        b.dwFlags=state==0?THBF_DISABLED:THBF_ENABLED;
        b.hIcon=thumbIcon(n==1?2:state==2?0:1);
        wcscpy_s(b.szTip,n==1?L"Stop batch":state==2?L"Resume":L"Pause");
    }
    if(SUCCEEDED(added?list->ThumbBarUpdateButtons(hwnd,2,buttons):list->ThumbBarAddButtons(hwnd,2,buttons))){
        added=true;lastState=state;
    }
    for(auto &b:buttons)if(b.hIcon)DestroyIcon(b.hIcon);
}
static bool miniMode=false;
extern "C" __declspec(dllexport) void SetMiniMode(BOOL enabled){miniMode=enabled!=FALSE;}
extern "C" __declspec(dllexport) void MinimumSize(HWND hwnd,int* width,int* height){
    const auto dpi=GetDpiForWindow(hwnd);
    *width=MulDiv(960,dpi,96);
    *height=MulDiv(640,dpi,96);
    MONITORINFO monitor={sizeof(MONITORINFO)};
    if(GetMonitorInfo(MonitorFromWindow(hwnd,MONITOR_DEFAULTTONEAREST),&monitor)){
        const RECT& work=monitor.rcWork;
        if(*width>work.right-work.left)*width=work.right-work.left;
        if(*height>work.bottom-work.top)*height=work.bottom-work.top;
    }
}
static NOTIFYICONDATAW tray{};
static UINT taskbarCreated;
static bool trayReady=false;
static bool addTray(HWND hwnd){
    tray.cbSize=sizeof(tray);tray.hWnd=hwnd;tray.uID=1;
    tray.uFlags=NIF_ICON|NIF_TIP|NIF_MESSAGE;
    tray.uCallbackMessage=WM_APP+753;
    wcscpy_s(tray.szTip,L"Auto Post Engine");
    wchar_t exe[MAX_PATH]={};
    GetModuleFileNameW(nullptr,exe,MAX_PATH);
    tray.hIcon=ExtractIconW(GetModuleHandleW(nullptr),exe,0);
    trayReady=Shell_NotifyIconW(NIM_ADD,&tray)!=FALSE;
    if(tray.hIcon)DestroyIcon(tray.hIcon);
    return trayReady;
}
extern "C" __declspec(dllexport) BOOL HasTray(){return trayReady;}
static LRESULT CALLBACK DeskProc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp,UINT_PTR id,DWORD_PTR data){
    if(msg==WM_GETMINMAXINFO&&!miniMode){
        auto result=DefSubclassProc(hwnd,msg,wp,lp);
        auto& point=reinterpret_cast<MINMAXINFO*>(lp)->ptMinTrackSize;
        int w,h;
        MinimumSize(hwnd,&w,&h);
        if(point.x<w)point.x=w;
        if(point.y<h)point.y=h;
        return result;
    }
    auto cb=reinterpret_cast<Callback>(data);
    if(msg==taskbarCreated)addTray(hwnd);
    if(msg==WM_APP+753){
        if(lp==WM_LBUTTONUP)cb(0);
        if(lp==WM_RBUTTONUP){
            auto menu=CreatePopupMenu();
            AppendMenuW(menu,MF_STRING,1,L"Open Auto Post Engine");
            AppendMenuW(menu,MF_STRING,2,L"Pause or resume");
            AppendMenuW(menu,MF_STRING,3,L"Stop batch");
            AppendMenuW(menu,MF_STRING,4,L"Exit");
            POINT pt;GetCursorPos(&pt);SetForegroundWindow(hwnd);
            auto item=TrackPopupMenu(menu,TPM_RETURNCMD|TPM_RIGHTBUTTON,pt.x,pt.y,0,hwnd,nullptr);
            DestroyMenu(menu);
            if(item)cb(item-1);
        }
        return 0;
    }
    if(msg==taskReady){added=false;TaskButtons(hwnd,lastState<0?0:lastState);}
    if(msg==WM_HOTKEY&&wp==hot){cb(0);return 0;}
    if(msg==WM_COMMAND&&HIWORD(wp)==THBN_CLICKED){
        if(LOWORD(wp)==501||LOWORD(wp)==502){cb(LOWORD(wp)-500);return 0;}
    }
    if(msg==WM_NCDESTROY){Shell_NotifyIconW(NIM_DELETE,&tray);UnregisterHotKey(hwnd,hot);RemoveWindowSubclass(hwnd,DeskProc,id);}
    return DefSubclassProc(hwnd,msg,wp,lp);
}
extern "C" __declspec(dllexport) BOOL Hotkey(HWND hwnd,BOOL enable){
    UnregisterHotKey(hwnd,hot);
    return !enable||RegisterHotKey(hwnd,hot,MOD_CONTROL|MOD_ALT|MOD_NOREPEAT,'P');
}
extern "C" __declspec(dllexport) void ConnectDesktop(HWND hwnd,Callback cb){
    taskbarCreated=RegisterWindowMessageW(L"TaskbarCreated");addTray(hwnd);
    taskReady=RegisterWindowMessage(L"TaskbarButtonCreated");
    SetWindowSubclass(hwnd,DeskProc,1,reinterpret_cast<DWORD_PTR>(cb));
}
extern "C" __declspec(dllexport) void SetIdentity(){
    SetCurrentProcessExplicitAppUserModelID(appId);
}
extern "C" __declspec(dllexport) void Efficiency(BOOL idle){
    PROCESS_POWER_THROTTLING_STATE state={PROCESS_POWER_THROTTLING_CURRENT_VERSION,
        idle?DWORD(PROCESS_POWER_THROTTLING_EXECUTION_SPEED):0, idle?DWORD(PROCESS_POWER_THROTTLING_EXECUTION_SPEED):0};
    SetProcessInformation(GetCurrentProcess(),ProcessPowerThrottling,&state,sizeof(state));
}
extern "C" __declspec(dllexport) HRESULT JumpTasks(){
    wchar_t exe[MAX_PATH];if(!GetModuleFileName(nullptr,exe,MAX_PATH))return E_FAIL;
    ComPtr<ICustomDestinationList> list;
    ComPtr<IObjectCollection> tasks;
    ComPtr<IObjectArray> removed;
    if(FAILED(CoCreateInstance(CLSID_DestinationList,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&list)))||
       FAILED(CoCreateInstance(CLSID_EnumerableObjectCollection,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&tasks))))return E_FAIL;
    UINT slots=0;
    if(FAILED(list->SetAppID(appId))||FAILED(list->BeginList(&slots,IID_PPV_ARGS(&removed))))return E_FAIL;
    for(auto page:{L"Queue",L"Calendar",L"Analytics",L"Settings"}){
        ComPtr<IShellLinkW> link;ComPtr<IPropertyStore> store;
        if(FAILED(CoCreateInstance(CLSID_ShellLink,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&link)))||FAILED(link.As(&store)))continue;
        link->SetPath(exe);link->SetArguments((std::wstring(L"--page ")+page).c_str());link->SetIconLocation(exe,0);
        PROPVARIANT title;
        if(SUCCEEDED(InitPropVariantFromString(page,&title))){
            store->SetValue(PKEY_Title,title);store->Commit();PropVariantClear(&title);tasks->AddObject(link.Get());
        }
    }
    if(FAILED(list->AddUserTasks(tasks.Get()))){list->AbortList();return E_FAIL;}
    return list->CommitList();
}
