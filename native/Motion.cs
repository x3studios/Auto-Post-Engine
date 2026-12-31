using System;
using System.Diagnostics;
using System.Numerics;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using Microsoft.UI.Composition;

namespace Studio;
internal sealed partial class Shell
{
    // Width affects hit testing and text layout. Retarget from the current
    // displayed value, and detach the frame callback as soon as it settles.
    sealed class ResizeMotion {
        readonly Stopwatch time=new();
        Action<double> apply;
        double start,end;
        public void Stop(){
            if(time.IsRunning)CompositionTarget.Rendering-=Frame;
            time.Reset();apply=null;
        }
        public void Run(double from,double to,bool instant,Action<double> update){
            Stop();
            if(instant||from==to){update(to);return;}
            start=from;end=to;apply=update;
            update(from);time.Start();CompositionTarget.Rendering+=Frame;
        }
        void Frame(object sender,object args){
            double t=Math.Min(1,time.Elapsed.TotalMilliseconds/210);
            var update=apply;
            if(t==1){Stop();update(end);}
            else update(start+(end-start)*(1-Math.Pow(1-t,3)));
        }
    }
    static Grid Adaptive(params FrameworkElement[] cells){
        var grid=Split(cells);
        grid.RowSpacing=16;
        int last=cells.Length;
        grid.SizeChanged+=(_,e)=>{
            int columns=e.NewSize.Width<490?1:cells.Length>2&&e.NewSize.Width<760?2:cells.Length;
            if(last==columns)return;
            last=columns;
            grid.ColumnDefinitions.Clear();grid.RowDefinitions.Clear();
            for(int i=0;i<columns;i++)grid.ColumnDefinitions.Add(new ColumnDefinition());
            for(int i=0;i<cells.Length;i++){
                if(i%columns==0)grid.RowDefinitions.Add(new RowDefinition{Height=GridLength.Auto});
                Grid.SetColumn(cells[i],i%columns);Grid.SetRow(cells[i],i/columns);
            }
        };
        return grid;
    }
    // One clock keeps the whole page in visual order, including when a
    // background refresh replaces the panel partway through its entrance.
    readonly Stopwatch entranceTime=new();
    readonly System.Collections.Generic.List<(UIElement item,double opacity,double delay)> entrance=new();
    bool fadeHeading;
    void FinishEntrance(){
        if(entranceTime.IsRunning)CompositionTarget.Rendering-=EntranceFrame;
        entranceTime.Reset();
        foreach(var row in entrance)row.item.Opacity=row.opacity;
        entrance.Clear();
    }
    void BeginEntrance(StackPanel panel,bool animate,bool newHeading){
        bool resume=!animate&&entranceTime.IsRunning;
        double elapsed=resume?entranceTime.Elapsed.TotalMilliseconds:0;
        FinishEntrance();
        if(reduced||mini||!AppWindow.IsVisible||(!animate&&!resume))return;
        if(!resume)fadeHeading=newHeading;
        if(fadeHeading)entrance.Add((heading,heading.Opacity,0));
        double delay=fadeHeading?36:0;
        foreach(var item in panel.Children){
            if(item.Visibility==Visibility.Collapsed)continue;
            entrance.Add((item,item.Opacity,delay));
            // Keep long lists responsive without letting later rows jump ahead.
            delay+=Math.Min(32,(320-delay)*.25);
        }
        entrance.Add((status,status.Opacity,delay));
        entranceOffset=elapsed;
        entranceTime.Start();
        CompositionTarget.Rendering+=EntranceFrame;
        EntranceFrame(null,null);
    }
    double entranceOffset;
    void EntranceFrame(object sender,object args){
        double ms=entranceOffset+entranceTime.Elapsed.TotalMilliseconds;
        foreach(var row in entrance){
            double t=Math.Clamp((ms-row.delay)/145,0,1);
            row.item.Opacity=row.opacity*(1-Math.Pow(1-t,3));
        }
        if(ms>=entrance[entrance.Count-1].delay+145)FinishEntrance();
    }
    void Reveal(UIElement item,int delay=0){
        if(reduced)return;
        var c=CompositionTarget.GetCompositorForCurrentThread();
        var fade=c.CreateScalarKeyFrameAnimation();
        fade.Target="Opacity";fade.InsertKeyFrame(0,.25f);fade.InsertKeyFrame(1,1,Ease(c));
        fade.DelayBehavior=AnimationDelayBehavior.SetInitialValueBeforeDelay;
        fade.DelayTime=TimeSpan.FromMilliseconds(delay);fade.Duration=TimeSpan.FromMilliseconds(150);
        item.StartAnimation(fade);
    }
    void Pop(FrameworkElement item){
        if(reduced)return;
        item.CenterPoint=new Vector3((float)item.ActualWidth/2,(float)item.ActualHeight/2,0);
        var c=CompositionTarget.GetCompositorForCurrentThread();
        var spring=c.CreateSpringVector3Animation();
        spring.Target="Scale";spring.InitialValue=new Vector3(.82f,.82f,1);spring.FinalValue=Vector3.One;
        spring.Period=TimeSpan.FromMilliseconds(165);spring.DampingRatio=.72f;
        item.StartAnimation(spring);
    }
    async void Dismiss(){
        dismiss.Stop();
        if(!reduced){
            var c=CompositionTarget.GetCompositorForCurrentThread();
            var fade=c.CreateScalarKeyFrameAnimation();fade.Target="Opacity";
            fade.InsertKeyFrame(0,1);fade.InsertKeyFrame(1,0);fade.Duration=TimeSpan.FromMilliseconds(110);
            info.StartAnimation(fade);
            await System.Threading.Tasks.Task.Delay(120);
        }
        if(!dismiss.IsEnabled){info.IsOpen=false;info.Opacity=1;}
    }
    async void MeasureMotion(TextBlock output){
        var timer=Stopwatch.StartNew();
        double previous=0,worst=0;
        int frames=0;
        void Sample(object sender,object args){
            double now=timer.Elapsed.TotalMilliseconds;
            if(frames++>0)worst=Math.Max(worst,now-previous);
            previous=now;
        }
        output.Text="Measuring rendering for 4 seconds. Try opening the sidebar.";
        CompositionTarget.Rendering+=Sample;
        try{await System.Threading.Tasks.Task.Delay(4000);}
        finally{CompositionTarget.Rendering-=Sample;}
        output.Text=$"{frames/timer.Elapsed.TotalSeconds:F1} render callbacks/s   ·   Longest interval {worst:F1} ms";
    }
}
