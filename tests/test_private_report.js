const fs=require("fs"),assert=require("node:assert/strict"),path=require("path");
const html=fs.readFileSync(fs.existsSync("system-analysis.html")?"system-analysis.html":path.join(__dirname,"../static/system-analysis.html"),"utf8");
const source=html.slice(html.indexOf("const reportText="),html.indexOf("function labels(){"));
let language="de",download,filename,clicks=0;
const secret="PRIVATE-DoNotShare";
const peer="192.168.178.224",docker="Docker 123456abcdef";
const episode={kind:"io",start:1234567800,end:1234567860,seconds:120,samples:2,psi:32,wait:2,scans:1,busy:[[secret,1]],io:[[secret,docker,"r",3200]],blocked:[[docker,secret,2]],clients:[[docker,secret,1]],peers:[[peer,9000]]};
const fixture={wakeAudit:{summary:[{device:secret,events:1,transitions:1,estimated:0,quiet:0,legacy:0,period:60,top:[[secret,1]]}],first:[{device:secret,ts:1234567800,idle:400,status:secret,local:[secret,secret],sources:[[docker,secret,"both",secret,secret]]}],count:5,wakes:1,events:[[1234567800,secret,secret,secret]]},start:episode.start,count:2,latest:{ts:episode.end,hostname:secret},hardware:{serial:secret},activity:{count:1,threshold:20,names:{[docker]:secret},devices:{[secret]:{[docker]:[2,3]}}},diagnosis:{episodes:[episode],tools:[[docker,secret,1,1,20,20,1,1]]},network:{ok:true,labels:{[peer]:secret},links:{[secret]:[2500,12,33,22,44,60]},peers:[[peer,"lan","in","Plex",1,2,123,9000,2,1],["fd00::42",secret,secret,secret,1,2,1,2,3,4]]},summary:{cpu:{avg:secret,max:94}}};
const nodes={saPeriod:{value:"24h"},saReport:{disabled:false},saMap:{hidden:true}};
const env={crypto:require("crypto").webcrypto,locale:()=>"de-DE",lang:()=>language,$:id=>nodes[id],fetch:async url=>{assert(url.startsWith("/api/system-analysis?period=24h&report_zone="));return {ok:true,json:async()=>fixture}},URL:{createObjectURL(blob){download=blob;return "blob:test"},revokeObjectURL(){}},el:()=>({click(){clicks++;filename=this.download},remove(){}}),document:{body:{append(){}}},setTimeout:f=>f(),window:{alert(){throw Error("unexpected alert")}}};
const api=new Function(...Object.keys(env),source+"\nreturn {buildPrivateReport,downloadPrivateReport,localReports}")( ...Object.values(env));
fixture.report={span:86400,night:21600,nightIO:[[secret,docker,"r",1000]],nightTX:[[peer,120]],cover:{night_system:60,system:60,night_io:60},copies:[[secret,secret,1234567800,1234567860,20,1,1]],copyCount:1};
function verify(s){
 for(const token of [peer,docker,secret,"fd00::42","1234567800","1234567860","123456abcdef"])assert(!s.includes(token));
 assert(s.includes("Peer-1")&&s.includes("Container-1")&&s.includes("Disk-1"));
}
(async()=>{
 fixture.stability={count:1,incidents:[[episode.start,episode.end,true,[[episode.start,["blocked",secret],11,86,8,1,87,65,302,158,[[docker,secret,387,387]],[[secret,10,1,4,50]]]]]],owners:[[secret,10,1,4,50]],services:[[secret,45,23000,["5","max","max","max 100000"]]]};
 assert(api.buildPrivateReport(fixture,"24h").includes("387/387"));
 fixture.stability.surges=[[episode.start,episode.end,null,[[docker,secret,123]],[[secret,docker,1048576]],[[secret,5]],201,87]];
 fixture.stability.monitor=[5,60,8,2];
 fixture.stability.writes=[[10485760,2],[1048576,2],[0,2]];
 assert(api.buildPrivateReport(fixture,"24h").includes("SQLite"));
 fixture.stability.version="0.32.108-beta.24";
 fixture.stability.rates=Array.from({length:13},()=>[1048576,1800]);
 const measured=api.buildPrivateReport(fixture,"24h");
 for(const word of ["0.32.108-beta.24","SQLite","SMART Cache","GET","PUT","0 h 30 min","48"])assert(measured.includes(word),word);
 const unc="//"+peer+"/"+secret;
 fixture.netDrives={drives:[{src:unc,proto:"SMB",access:{[docker]:secret},opened:{[docker]:2},n:2,read:4096,write:64,peaks:1,plex:1,errors:0}],stats:{read:2,readTime:500,readMax:700}};
 episode.remote=[[unc,1]];
 const redacted=api.buildPrivateReport(fixture,"24h");
 verify(redacted);
 assert(redacted.includes("Share-1")&&redacted.includes("250"));
 const batch={...fixture,diagnosis:{...fixture.diagnosis,
  days:{"2026-12-25":[{observed:2,peaks:1,copy:1},{observed:1,peaks:1,maintenance:1}]},
  episodes:Array.from({length:251},(_,i)=>({...episode,context:{maintenance:1,[secret]:1},process_io:[[secret,"jbd2/"+secret,100]],start:episode.start+i}))}};
 const full=api.buildPrivateReport(batch,"7d");
 verify(full);
 assert(!full.includes("2026-12-25"));
 assert(full.includes("Plex-Wartung möglich")&&full.includes("jbd2"));
 assert.equal(full.match(/^### /gm).length,251);

 for(language of ["de","en","fr","es","pt"])verify(api.buildPrivateReport(fixture,secret));
 const opts=(apps,clock)=>api.buildPrivateReport(fixture,"24h","",null,{apps,clock});
 fixture.latest.activity={diagnosis:{workers:[[docker,"ffmpeg",secret,23.5,124,3600,"unknown"]]}};
 fixture.diagnosis.stalls=[[docker,"ffmpeg",secret,episode.start,1890,99.9]];
 assert(opts(false,false).includes("31.5"));
 fixture.diagnosis.photos=[[secret,6000,5,1200,episode.start,1,1]];
 Object.assign(fixture.wakeAudit.summary[0],{matched:5,period:60,related:[[secret,2]]});
 Object.assign(episode,{modes:[[docker,"Plex Transcoder","stream",2,123.4,234]],process_io:[[docker,secret,1234]],missing:1});
 fixture.activity.names[docker]="jdownloader2";
 assert(!opts(false,false).includes("JDownloader"));
 assert(opts(true,false).includes("Container-1 (JDownloader 2)"));
 assert(opts(false,false).includes("123.4 %"));
 verify(opts(true,true));
 fixture.activity.names[docker]="immich-server";
 const stamp=new Date(episode.start*1000).toTimeString().slice(0,5)+" · +0";
 for(language of ["de","en","fr","es","pt"]){
   for(const apps of [true,false])for(const clock of [true,false]){
     const report=opts(apps,clock);verify(report);
     assert.equal(report.includes("Container-1 (Immich)"),apps);
     assert.equal(report.includes(stamp),clock);
     assert(!report.includes("immich-server"));
   }
 }
 fixture.activity.names[docker]="plex-"+secret;
 verify(opts(true,true));
 fixture.activity.names[docker]="plex";
 assert(opts(true,false).includes("Container-1 (Plex)"));
 fixture.activity.names[docker]=secret;
 await api.downloadPrivateReport();
 assert.equal(clicks,1);assert(/^Disk-Monitor-24h-[A-F0-9]{8}\.md$/.test(filename));assert.equal(nodes.saMap.hidden,false);verify(await download.text());
 assert(!nodes.saReport.disabled);
 assert(api.localReports[0].rows.some(([k,v])=>k==="Peer-1"&&v.includes(peer)));
 assert((await download.text()).includes(api.localReports[0].id));
 if(process.argv[2]){
  language="de";
  const data=JSON.parse(fs.readFileSync(process.argv[2],"utf8"));
  const body=api.buildPrivateReport(data,"24h");
  for(const key of [...Object.keys(data.network.labels),...Object.keys(data.activity.names),...Object.keys(data.activity.devices)])assert(!body.split(/[^A-Za-z0-9_.:-]+/).includes(key));
  console.log("Historical export OK",body.length);
  if(process.argv[3])fs.writeFileSync(process.argv[3],body)
 }
 console.log("Privacy and download tests passed");
})().catch(err=>{console.error(err);process.exitCode=1});
