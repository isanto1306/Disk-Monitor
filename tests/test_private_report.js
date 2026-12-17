const fs=require("fs"),assert=require("node:assert/strict"),path=require("path");
const html=fs.readFileSync(fs.existsSync("system-analysis.html")?"system-analysis.html":path.join(__dirname,"../static/system-analysis.html"),"utf8");
const source=html.slice(html.indexOf("const reportText="),html.indexOf("function labels(){"));
let language="de",download,filename,clicks=0;
const secret="PRIVATE-DoNotShare";
const peer="192.168.178.224",docker="Docker 123456abcdef";
const episode={kind:"io",start:1234567800,end:1234567860,seconds:120,samples:2,psi:32,wait:2,scans:1,busy:[[secret,1]],io:[[secret,docker,"r",3200]],blocked:[[docker,secret,2]],clients:[[docker,secret,1]],peers:[[peer,9000]]};
const fixture={start:episode.start,count:2,latest:{ts:episode.end,hostname:secret},hardware:{serial:secret},activity:{count:1,threshold:20,names:{[docker]:secret},devices:{[secret]:{[docker]:[2,3]}}},diagnosis:{episodes:[episode],tools:[[docker,secret,1,1,20,20,1,1]]},network:{ok:true,labels:{[peer]:secret},links:{[secret]:[2500,12,33,22,44,60]},peers:[[peer,"lan","in","Plex",1,2,123,9000,2,1],["fd00::42",secret,secret,secret,1,2,1,2,3,4]]},summary:{cpu:{avg:secret,max:94}}};
const nodes={saPeriod:{value:"24h"},saReport:{disabled:false}};
const env={lang:()=>language,$:id=>nodes[id],fetch:async url=>{assert.equal(url,"/api/system-analysis?period=24h");return {ok:true,json:async()=>fixture}},URL:{createObjectURL(blob){download=blob;return "blob:test"},revokeObjectURL(){}},el:()=>({click(){clicks++;filename=this.download},remove(){}}),document:{body:{append(){}}},setTimeout:f=>f(),window:{alert(){throw Error("unexpected alert")}}};
const api=new Function(...Object.keys(env),source+"\nreturn {buildPrivateReport,downloadPrivateReport}")( ...Object.values(env));
function verify(s){
 for(const token of [peer,docker,secret,"fd00::42","1234567800","1234567860","123456abcdef"])assert(!s.includes(token));
 assert(s.includes("Peer-1")&&s.includes("Container-1")&&s.includes("Disk-1"));
}
(async()=>{
 for(language of ["de","en","fr","es","pt"])verify(api.buildPrivateReport(fixture,secret));
 await api.downloadPrivateReport();
 assert.equal(clicks,1);assert.equal(filename,"Disk-Monitor-24h.md");verify(await download.text());
 assert(!nodes.saReport.disabled);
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
