using System;
using System.IO;
using System.Linq;
using System.Diagnostics;
using System.Text.Json.Nodes;
using System.Globalization;
using Microsoft.UI.Xaml;
using Microsoft.UI.Xaml.Controls;
using Microsoft.UI.Xaml.Media;
using System.Collections.Generic;
using IOPath=System.IO.Path;

namespace Studio;
internal sealed partial class Shell
{
    async void Colour(){
        var picker=new ColorPicker{IsAlphaEnabled=false};
        if(await Ask("Accent colour",picker,"Use colour")){
            var c=picker.Color;
            string hex=$"{c.R:X2}{c.G:X2}{c.B:X2}";
            File.WriteAllText(IOPath.Combine(Home,"accent.txt"),hex);
            ApplyAccent(hex);Render(false);
        }
    }
    TextBlock Gpu(){
        var label=Text("GPU   ·   Checking availability…",13);
        var timer=new DispatcherTimer{Interval=TimeSpan.FromSeconds(15)};
        bool waiting=false;
        async void Sample(){
            if(waiting || smoke)return;
            waiting=true;
            try{
                var cmd=new ProcessStartInfo("powershell.exe"){
                    CreateNoWindow=true,UseShellExecute=false,RedirectStandardOutput=true};
                cmd.ArgumentList.Add("-NoProfile");cmd.ArgumentList.Add("-NonInteractive");cmd.ArgumentList.Add("-Command");
                cmd.ArgumentList.Add("(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine | Measure-Object UtilizationPercentage -Maximum).Maximum");
                using var p=Process.Start(cmd);
                var value=(await p.StandardOutput.ReadToEndAsync()).Trim();
                label.Text=int.TryParse(value,out var n)?$"Busiest GPU engine   ·   {n}%":"GPU counters unavailable";
            }catch(Exception){label.Text="GPU counters unavailable";}
            finally{waiting=false;}
        }
        timer.Tick+=(_,_)=>Sample();label.Loaded+=(_,_)=>{timer.Start();Sample();};label.Unloaded+=(_,_)=>timer.Stop();
        return label;
    }
    int days;
    string platform="All";
    void Export(bool pdf,bool history=false)=>Send("export","",new{history,pdf,days,platform});
    static long N(JsonNode row,int i)=>long.TryParse(row[i]?.ToString(),out long n)?n:0;
    static string Rate(JsonNode row)=>row[3]!=null && row[4]!=null && row[5]!=null && N(row,3)>0?
        ((N(row,4)+N(row,5))*100d/N(row,3)).ToString("0.00")+"%":"—";
    void Analytics(StackPanel panel){
        var links=Input("Published video links · one per line",S("links"));
        links.AcceptsReturn=true;links.MinHeight=68;
        var range=Pick("Publication dates",days==0?"Lifetime":days+" days","7 days","30 days","90 days","Lifetime");
        var source=Pick("Platform",platform,"All","YouTube","TikTok");
        panel.Children.Add(Tile(Column(links,Text("API access is required. Use Help for setup. Figures show lifetime totals for videos published during the selected period.",13),
            Row(Btn("Refresh",()=>Send("analytics",links.Text),true),Btn("CSV",()=>Export(false)),Btn("PDF",()=>Export(true)),Text(S("refreshed"),13)))));
        var metric=Pick("Rank videos by","Views","Views","Likes","Comments");
        panel.Children.Add(Split(range,source,metric));
        var graph=Column();panel.Children.Add(graph);
        void Draw(){
            graph.Children.Clear();
            var rows=Items("metrics").Where(v=>platform=="All"||v[0].ToString()==platform).ToArray();
            DateTime since=DateTime.Today.AddDays(1-days);
            DateTime Stamp(JsonNode row)=>DateTime.ParseExact(row[2].ToString(),"yyyy-MM-dd HH:mm",CultureInfo.InvariantCulture);
            var current=rows.Where(v=>days==0||Stamp(v)>=since).OrderByDescending(v=>N(v,3)).ToArray();
            var prior=rows.Where(v=>days>0&&Stamp(v)<since&&Stamp(v)>=since.AddDays(-days)).ToArray();
            Border Stat(string title,int index){
                string Sum(JsonNode[] set)=>set.Any(x=>x[index]!=null)?set.Sum(x=>N(x,index)).ToString("N0"):"—";
                return Tile(Column(Text(title,13),Accent(Sum(current),23),Text(days==0?"Lifetime":"Previous   "+Sum(prior),13)));
            }
            graph.Children.Add(Split(Stat("Views",3),Stat("Likes",4),Stat("Comments",5)));
            foreach(var pair in data["audience"].AsObject()){
                var account=pair.Value;
                var series=account["days"].AsObject().OrderBy(k=>k.Key).Where(k=>days==0||DateTime.ParseExact(k.Key,"yyyy-MM-dd",CultureInfo.InvariantCulture)>=since).ToArray();
                if(series.Length==0||platform!="All"&&!account["name"].ToString().StartsWith(platform))continue;
                long Count(int i)=>long.Parse(series[i].Value.ToString());
                graph.Children.Add(Tile(Text(account["name"]+"   ·   "+Count(series.Length-1).ToString("N0")+
                    (series.Length>1?$"   ·   Change {Count(series.Length-1)-Count(0):+#;-#;0}":"   ·   First observation"))));
            }
            if(current.Length==0){
                graph.Children.Add(Empty("\uE9D2","No published metrics in this period","Refresh your published links or choose a wider range."));
                return;
            }
            int field=3+metric.SelectedIndex;
            string unit=Value(metric);
            var ranked=current.Where(v=>v[field]!=null).OrderByDescending(v=>N(v,field)).Take(10).ToArray();
            var detail=Text(ranked.Length==0?"No reported "+unit+" for this selection.":"Point to or select a video for details.");
            var chart=Column(Text("Top videos by "+unit,18,true),detail);
            long max=Math.Max(1,ranked.Select(v=>N(v,field)).DefaultIfEmpty(0).Max());
            foreach(var v in ranked){
                string summary=$"{v[0]}   ·   {v[2]}   ·   {N(v,field):N0} {unit}   ·   {Rate(v)} engagement";
                var bar=new ProgressBar{Maximum=max,Value=N(v,field),Height=10};
                var b=Btn("",()=>detail.Text=summary);
                b.HorizontalAlignment=HorizontalAlignment.Stretch;
                b.HorizontalContentAlignment=HorizontalAlignment.Stretch;
                b.Content=Column(Text(Short(v[1].ToString())+"   ·   "+N(v,field).ToString("N0")),bar);
                b.PointerEntered+=(_,_)=>detail.Text=summary;
                b.GotFocus+=(_,_)=>detail.Text=summary;
                b.ContextFlyout=Actions(("Copy title",()=>Copy(v[1].ToString())),("Copy metrics",()=>Copy(summary)));
                chart.Children.Add(b);
            }
            graph.Children.Add(Tile(chart));
            foreach(var group in current.GroupBy(v=>v[0].ToString())){
                var measured=group.Where(v=>v[3]!=null).ToArray();
                if(measured.Length==0)continue;
                graph.Children.Add(Text($"{group.Key}   ·   {group.Count()} videos   ·   {measured.Sum(v=>N(v,3)):N0} views",17,true));
                var heat=Column(Text("Mean views by local hour · select a tile for details",13));
                var tip=Text("Brighter cells have higher average views.");
                var means=Enumerable.Range(0,24).Select(h=>measured.Where(v=>Stamp(v).Hour==h).Select(v=>(double)N(v,3)).DefaultIfEmpty(-1).Average()).ToArray();
                for(int band=0;band<3;band++){
                    var buttons=new List<FrameworkElement>();
                    foreach(int h in Enumerable.Range(band*8,8)){
                        var b=Btn(h.ToString("D2"),()=>tip.Text=$"{h:D2}:00   ·   {means[h]:N0} mean views");
                        b.HorizontalAlignment=HorizontalAlignment.Stretch;b.IsEnabled=means[h]>=0;
                        if(b.IsEnabled)b.Background=new SolidColorBrush(Windows.UI.Color.FromArgb((byte)(40+155*means[h]/Math.Max(1,means.Max())),38,145,202));
                        buttons.Add(b);
                    }
                    heat.Children.Add(Split(buttons.ToArray()));
                }
                heat.Children.Add(tip);graph.Children.Add(Tile(heat));
            }
            foreach(var line in Items("highlights"))graph.Children.Add(Accent(line.ToString()));
            foreach(var v in current)graph.Children.Add(Tile(Column(Text(v[0]+" · "+v[1],16,true),Text(v[2]+"  ·  "+Rate(v)+" engagement",13),
                Text((v[3]?.ToString()??"—")+" views    "+(v[4]?.ToString()??"—")+" likes    "+(v[5]?.ToString()??"—")+" comments"))));
        }
        metric.SelectionChanged+=(_,_)=>Draw();
        range.SelectionChanged+=(_,_)=>{days=new[]{7,30,90,0}[range.SelectedIndex];Draw();};
        source.SelectionChanged+=(_,_)=>{platform=source.SelectedItem.ToString();Draw();};Draw();
    }
}
