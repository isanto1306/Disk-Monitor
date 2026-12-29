const fs=require("fs"),assert=require("assert");
class Element {
 constructor(){this.style={};this.children=[];this.options=[]}
 append(...n){this.children.push(...n)}
 get firstChild(){return {textContent:this.textContent}}
 get lastElementChild(){return this.children.at(-1)}
 getAttribute(k){return this[k]}
 focus(){}
 insertBefore(){}
 setAttribute(k,v){this[k]=v}
 showModal(){this.open=true}
 close(){this.open=false}
 addEventListener(ev,f){this["on"+ev]=f}
 replaceChildren(...args){this.children=args}
}
const nodes={},document={addEventListener(){},documentElement:{},body:new Element(),getElementById:id=>id==="saButton"?null:nodes[id]??=new Element(),querySelector:()=>new Element(),createElement:()=>new Element(),createElementNS:()=>new Element()};
class MutationObserver{observe(){}}
const script=fs.readFileSync(require("path").join(__dirname,"../static/system-analysis.html"),"utf8").split('<script id="disk-monitor-system-analysis-script">')[1].split('</script>')[0];
eval(script.replace("labels();\n})();",`labels();
for(const language of ["de","en","pt","fr","es"]){
 document.documentElement.lang=language;
 const sample16=new Element();
 renderWakeAudit(sample16,{count:0,wakes:0,events:[],summary:[{device:"sdi",period:60,events:1,transitions:1,quiet:0,estimated:0,legacy:0,top:[["mergerfs.service",1]]}],first:[{v:16,transition:true,ts:999,device:"sdi",status:"STANDBY",idle:302,read:400,sources:[["test.service","photos","client",null,null]]}]});
 assert(JSON.stringify(sample16).includes("≈ 60 s") && JSON.stringify(sample16).includes("mergerfs.service × 1") && JSON.stringify(sample16).includes("test.service"));
 const sample12=new Element();renderWakeAudit(sample12,{count:0,wakes:0,events:[],first:[{ts:999,device:"sde",status:"STANDBY",idle:302,read:400,sources:[["Docker abc","ffmpeg","both","plex",null]]}]});assert(JSON.stringify(sample12).includes("Docker · plex"));
 const sample11=new Element();renderWakeAudit(sample11,{wakes:1,count:2,events:[[1711000000,"sda","first-install","dd"],[1711000100,"sdb","manual-refresh","smart"]]});assert(JSON.stringify(sample11).includes("sda"));
 const sample5=new Element(),id5="Docker b05e32d67418"; renderActivity(sample5,{devices:{md0:{[id5]:[3,4]}},names:{},docker:"missing",apps:{[id5]:"my-plex"},hints:{[id5]:"run.sh"},events:[],threshold:20,count:0},{});assert(JSON.stringify(sample5).includes("AppData · my-plex"));assert(!JSON.stringify(sample5).includes("run.sh"));
 const sample=new Element(),id="Docker b05e32d67418"; renderActivity(sample,{devices:{md0:{[id]:[3,4]}},names:{[id]:"real-name"},hints:{},events:[[1234,20,5,1,[["foo","42",id,3,4]],[["foo","42",id]],[["md0",id,3,4]]]],threshold:20,count:1},{}); const visible=JSON.stringify(sample,(key,val)=>key==="title"?undefined:val);assert(!visible.includes("b05e32d67418"));assert.equal(visible.split("Docker · real-name").length,5);
 const box=new Element();renderActivity(box,{devices:{sdi:{Movies:[23456,0]}},hints:{},events:[[14500,20,5,1,[["ffmpeg","12","Movies",100,5]],[["ffmpeg","12","Movies"]],[["sdi","Movies",100,5]]]],threshold:20,count:1},{});assert(JSON.stringify(box).includes("ffmpeg"));
 data={profile:{source:"auto"},hardware:{cpus:[{part:"Ryzen 7",threads:16}],gpus:[{part:"Radeon",pci:"1002:15e7"}],modules:[{Locator:"DIMM 0",Rank:"1","Type Detail":"Synchronous Unbuffered (Unregistered)"},{Locator:"DIMM 0",Rank:"2","Total Width":"72 bits","Data Width":"64 bits",Size:"16 GB"}]},latest:{ts:10,ram_source:"rapl",ram_w:4,sensors:{"fan RPM":800}},history:[{ts:1},{ts:2}],ram_sources:{legacy:40,manual:1,rapl:2},totals:{},count:2};

data.wakeAudit={count:0,wakes:0,events:[],first:[]};
data.stability={count:1,incidents:[[3600,4206,false,[[3600,["media"],11,86,8,1,87,65,302,158,[["icewhale-files.service","mediainfo",387,387]]]]]]};
data.netDrives={drives:[{proto:"SMB",src:"//test/share",n:1,read:1024,write:0,errors:0,peaks:1,plex:1,access:{app:"big-bear-plex"},opened:{app:1}}],stats:{read:2,readTime:500,readMax:700}};
data.network={links:{eth0:[1000,1,1,1,1,1]},hours:[],peers:[],names:{},labels:{},dock:{foo:[12,23]},ok:true};
data.latest.activity={diagnosis:{workers:[["worker.service","ffmpeg","524",3.1,50,300,"unknown"]]}};
data.wakeAudit.summary=[{device:"sdi",events:0,top:[],matched:5,period:60,related:[["reader",4]]}];
data.diagnosis={episodes:[{kind:"io",start:3600,end:3660,seconds:60,samples:1,scans:0,psi:30,wait:2,peers:[],candidates:[],clients:[],blocked:[],io:[],modes:[["plex","Plex Transcoder","stream",1,15,300]],missing:1,process_io:[["plex","Plex Transcoder",100]]}],photos:[["md0",512,5,200,3600,1,1]],tools:[],services:[],media:[],clients:[]};
data.activity={devices:{md0:{plex:[3,4]}},events:[],threshold:20,count:0};
data.diagnosis.days={"2026-12-25":[{observed:2,peaks:1,copy:1},{observed:1,peaks:1,maintenance:1}]};
data.diagnosis.episodes[0].context={maintenance:1};
data.latest.ts=Date.now()/1000;
data.latest.activity.diagnosis.stalls=[["worker.service","ffmpeg","524",99.9,1800,"123"]];
data.diagnosis.stalls=[["worker.service","ffmpeg","524",data.latest.ts,1800,99.9]];
nodes.saScroll=new Element();nodes.saScroll.scrollTop=720;dialog.open=true;render();
assert(JSON.stringify(nodes.saContent.children[0]).includes(stallTitle()));
assert(JSON.stringify(nodes.saContent.children[0]).includes("PID 524"));
data.latest.activity.diagnosis.stalls=[];render();
assert(!JSON.stringify(nodes.saContent.children[0]).includes("PID 524"));
let tiles=()=>nodes.saContent.children.find(n=>n.className==="sa-grid sa-launchers").children;
assert.equal(tiles().length,9);
if(language==='de')console.log(tiles().map(t=>t.children[1].textContent));
const items=nodes.saContent.children;
const lower=items.slice(items.findIndex(n=>n.children===tiles())+1);
assert(JSON.stringify(lower).includes("worker.service"));
assert.deepEqual(lower.map(n=>n.children[0].textContent),[
 tr("Systemdienste","System services"),tr("FFmpeg-Zuordnung (aktuell)","FFmpeg ownership (current)"),
 tr("Datenträger-I/O (aktuell)","Disk I/O (current)"),tr("Hardware-Sensoren (Momentaufnahme)","Hardware sensors (snapshot)"),
 word("board"),"CPU","GPU",word("modules")]);
assert(fs.readFileSync(require("path").join(__dirname,"../static/system-analysis.html"),"utf8").includes('<section id="saProfile" class="sa-panel">'));
for(let i=0;i<9;i++){
 const tile=tiles()[i];tile.onclick();assert(detailBox.open);
 assert.equal(activeTitle,tile.children[1].textContent);
 if(i===0)assert(JSON.stringify(detailBox.lastElementChild).includes("reader × 4"));
 if(i===1)assert(JSON.stringify(detailBox.lastElementChild).includes("387/387"));\n if(i===5)assert(JSON.stringify(detailBox.lastElementChild).includes("big-bear-plex"));
 if(i===7)assert(JSON.stringify(detailBox.lastElementChild).includes("ZimaOS Photos") && JSON.stringify(detailBox.lastElementChild).includes(workerRole("stream")));
 detailBox.lastElementChild.scrollTop=55;
 render();assert(detailBox.open);assert.equal(detailBox.lastElementChild.scrollTop,55);
 assert.equal(nodes.saScroll.scrollTop,720);
 detailClose.onclick();detailBox.onclose();assert(!detailBox.open);
}
}
console.log("9 tiles x 5 languages OK");
})();`))
