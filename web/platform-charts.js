'use strict';
const PlatformCharts = (() => {
  const ink='#243850',gold='#B49258',muted='#647382',axis='#DDDCD4',grid='#EEECE5';
  const palette=['#203B56','#B19563','#78938D','#9CAEC0','#D5BC86','#A59C9F','#647B8E'];
  const textStyle={fontFamily:'"Desk Sans", "Segoe UI", sans-serif',fontSize:11,color:muted};
  const label={color:muted,fontSize:10,hideOverlap:true};
  const valueAxis={type:'value',axisLabel:label,splitNumber:4,splitLine:{lineStyle:{color:grid,type:'dashed'}}};
  const categoryAxis={type:'category',axisLabel:label,axisLine:{lineStyle:{color:axis}},axisTick:{show:false}};
  const tip={trigger:'axis',renderMode:'richText',confine:true,backgroundColor:'#FFFFFF',borderColor:axis,textStyle:{color:ink,fontSize:12}};
  function trendRows(days) {
    const rows=new Map();
    for(const d of days) {
      const day=rows.get(d.arrival_date)||{arrival_date:d.arrival_date,bookings:0,expected:0,baseline:0};
      for(const key of ['bookings','expected','baseline']) day[key]+=d[key]||0;
      rows.set(d.arrival_date,day);
    }
    return [...rows.values()].sort((a,b)=>a.arrival_date.localeCompare(b.arrival_date));
  }
  function mount(data) {
    const result=[];
    function add(id,config) {
      const node=document.getElementById(id);
      if(!node) return;
      const c=echarts.init(node,null,{renderer:'canvas'});
      c.setOption({animation:false,textStyle,tooltip:tip,color:palette,...config});
      result.push(c);
    }
    const days=trendRows(data.days);
    if(days.length) add('trend-chart',{
      legend:{top:4,left:0,itemWidth:16,itemHeight:6,textStyle},
      grid:{top:48,bottom:12,left:4,right:15,containLabel:true},
      xAxis:{...categoryAxis,boundaryGap:days.length===1,data:days.map(d=>shortDate(d.arrival_date))},yAxis:valueAxis,
      series:[['bookings','Bookings',ink],['expected','Expected arrivals',gold],['baseline','Baseline','#91A5A3']].map(([key,name,color],i)=>({
        name,type:'line',data:days.map(d=>Number(d[key].toFixed(1))),showSymbol:days.length<14,symbolSize:5,
        lineStyle:{color,width:i===2?1.6:2.4,type:i===2?'dashed':'solid'},itemStyle:{color},smooth:0.18,
        areaStyle:i===0?{color:new echarts.graphic.LinearGradient(0,0,0,1,[{offset:0,color:'#b6c4cd99'},{offset:1,color:'#b6c4cd04'}])}:undefined
      }))
    });
    const groups=data.groups;
    const allChannels=groups.distribution_channel||[];
    const channels=allChannels.slice(0,6);
    if(allChannels.length>6) {
      const remaining=allChannels.slice(6);
      channels.push({label:'Remaining '+remaining.length+' channels',bookings:remaining.reduce((total,g)=>total+g.bookings,0)});
    }
    if(channels.length) add('channel-chart',{
      tooltip:{...tip,trigger:'item'},legend:{orient:'vertical',right:5,top:'middle',width:'38%',itemWidth:9,itemHeight:9,icon:'circle',textStyle:{...textStyle,width:99,overflow:'truncate'}},
      series:[{name:'Bookings',type:'pie',center:['30%','49%'],radius:['46%','72%'],avoidLabelOverlap:true,label:{show:false},itemStyle:{borderWidth:2,borderColor:'#fff'},
        data:channels.map(g=>({name:g.label,value:g.bookings}))}],
      title:{text:num(data.kpis.bookings),subtext:'Bookings',left:'29%',top:'37%',textAlign:'center',itemGap:2,
        textStyle:{fontFamily:'Desk Display, Georgia, serif',fontSize:24,fontWeight:'normal',color:ink},subtextStyle:{...textStyle,fontSize:10}}
    });
    const lead=groups.lead_time||[];
    if(lead.length) add('lead-chart',{
      grid:{top:22,bottom:8,left:3,right:10,containLabel:true},
      xAxis:{...categoryAxis,data:lead.map(d=>d.label),axisLabel:{...label,interval:0,fontSize:9}},
      yAxis:{...valueAxis,axisLabel:{...label,formatter:'{value}%'}},
      series:[{name:'Non-arrival rate (%)',type:'line',data:lead.map(g=>Number.isFinite(g.non_arrival_rate)?Number((100*g.non_arrival_rate).toFixed(1)):null),
        symbol:'circle',symbolSize:7,itemStyle:{color:ink},lineStyle:{width:2.5,color:ink},areaStyle:{color:new echarts.graphic.LinearGradient(0,0,0,1,[{offset:0,color:'#bccdd9'},{offset:1,color:'#f8fafb'}])}}]
    });
    for(const [key,id,color] of [['market_segment','segment-chart',ink],['customer_type','customer-chart',gold]]) {
      const items=(groups[key]||[]).slice(0,8).reverse();
      if(items.length) add(id,{
        grid:{top:10,bottom:12,left:4,right:20,containLabel:true},xAxis:valueAxis,
        yAxis:{...categoryAxis,data:items.map(x=>x.label),axisLabel:{...label,width:95,overflow:'truncate'}},
        series:[{name:'Bookings',type:'bar',barMaxWidth:19,data:items.map(x=>x.bookings),itemStyle:{color,borderRadius:[0,3,3,0]}}]
      });
    }
    return result;
  }
  return {mount,trendRows};
})();
