const fs=require('fs'),vm=require('vm'),assert=require('assert');
let nodes=[],body=[];
function node(tag){
 const obj={focus(){},replaceChildren(){this.children=[]},tag,style:{},children:[],append(x){this.children.push(x)},remove(){body=body.filter(i=>i!==this)},setAttribute(){},showModal(){this.open=true},close(){this.open=false;this.onclose()}};
 nodes.push(obj);return obj;
}
const ctx={crypto:require('node:crypto').webcrypto,TextEncoder,atob,btoa,document:{createElement:node,body:{append(n){body.push(n)}},getElementById:id=>body.find(i=>i.id===id)},history:{pushState(){},replaceState(){}},location:{pathname:'/'},addEventListener(){}};
ctx.window=ctx;ctx.Event=Event;ctx.dispatchEvent=()=>{};
vm.runInNewContext(fs.readFileSync(require('path').join(__dirname,'picker.js'),'utf8').replace('__CHANNELS__',JSON.stringify(['openai','relay1','relay2'].map(id=>({name:id,id,model:id+'-model'})))).replace('__DEFAULT_CHANNEL__',JSON.stringify('openai')),ctx);
let count=0;
const api=ctx.__desktopChannels;
for(const [i,id] of ['openai','relay1','relay2'].entries()){
 api.choose(()=>{api.bind(i);count++});api.choose(()=>count++);
 body[0].children[i+1].onclick();
 assert.equal(body.length,0);
 assert.equal(api.current(),null);
 assert.equal(api.draft(i).id,id);
}
for(const id of [0,1,2]){
 const scope={kind:"local",clientThreadId:id};
 assert.equal(api.relay(scope,"local",null),id!==0);
 assert(!api.relay(scope,"remote",null));
 assert(!api.relay(scope,"local","other","openai"));
 assert(!api.relay({...scope,placement:"side"},"local",null));
}
assert.equal(api.reasons("usage-limit,reserve-limit",true),"");
const params={cwd:'/project',config:{other:true},collaborationMode:{settings:{model:'old'}}};
assert.strictEqual(api.apply('existing',params,'local'),params);
assert.throws(()=>api.apply(1,params,'remote'));
for(const i of [2,0,1]){
 const next=api.apply(i,params,'local');
 assert.equal(!!next.skipAutoTitleGeneration,i!==0);
 assert.equal(next.config.model_provider,api.draft(i).id);
 assert.equal(next.collaborationMode.settings.model,api.draft(i).model);
 assert.equal(next.cwd,'/project');assert(next.config.other);
 api.finish(i);assert.equal(api.draft(i),undefined);
}
assert.equal(params.collaborationMode.settings.model,'old');
api.choose(()=>count++);body[0].children.at(-1).onclick();assert.equal(count,3);
console.log('draft isolation passed');

async function quotas(){
 const profiles=[{id:'openai',name:'codex'},{id:'desktop_account_2',name:'codex2',account:true},
   {id:'desktop_account_3',name:'codex3',account:true},{id:'relay',name:'Bridge'}];
 const context={document:{createElement:tag=>({...node(tag),style:{},replaceChildren(){this.children=[]}})},setTimeout,clearTimeout};
 context.window=context;
 let offline=false;
 const subscribers=new Set(),reads=[];
 const scope={queryClient:{getQueryCache:()=>({subscribe(fn){subscribers.add(fn);return ()=>subscribers.delete(fn)}})}};
 function emit(queryKey){for(const fn of subscribers)fn({type:'updated',action:{type:'success'},query:{queryKey}})}
 const rpc={V(s,host){
   assert.strictEqual(s,scope);assert.equal(host,'local');
   return {async sendRequest(method,{desktopQuotaProfile:profile}){
   reads.push(profile);assert.equal(method,'account/rateLimits/read');
   if(offline||profile==='openai')throw Error('offline');
   if(profile==='desktop_account_3')return {profile,windows:[],metered:true};
   return {profile,windows:[{usedPercent:17,windowDurationMins:300,resetsAt:1900000000},{usedPercent:100,windowDurationMins:10080}]};
 }}}};
 vm.runInNewContext(fs.readFileSync(require('path').join(__dirname,'picker.js'),'utf8').replace('__CHANNELS__',JSON.stringify(profiles)),context);
 const view=context.__desktopChannels,root=context.document.createElement('div');
 const text=n=>(n.textContent||'')+n.children.map(text).join('');
 const dispose=view.quotaRef(scope,rpc)(root);
 try{
   await new Promise(resolve=>setImmediate(resolve));
   assert.deepEqual(reads,['desktop_account_2','desktop_account_3']);
   emit(['rate-limit-status','image-generation','model',123]);
   emit(['unrelated']);
   assert.deepEqual(reads,['desktop_account_2','desktop_account_3']);
   emit(['rate-limit-status','user','account']);
   emit(['rate-limit-status']);
   await new Promise(resolve=>setImmediate(resolve));
   assert.equal(reads.length,4);assert(!reads.includes('openai'));
   view.updateActive({},'local','thread','desktop_account_2');
   assert.match(text(root),/codex2 · 当前.*83%.*重置.*0%/);
   assert(!text(root).includes('额度请求失败'));assert.match(text(root),/副账号额度/);
   assert.match(text(root),/按量计费/);
   assert.match(view.exhausted('desktop_account_2'),/codex2.*每周额度已用尽/);
   assert.equal(view.exhausted('openai'),'');
   assert.equal(view.exhausted('relay'),'');
   offline=true;
   root.children[0].children[0].onclick({stopPropagation(){}});
   await new Promise(resolve=>setImmediate(resolve));
   assert.match(text(root),/上次数据.*83%/);
   offline=false;
   root.children[0].children[0].onclick({stopPropagation(){}});
   await new Promise(resolve=>setImmediate(resolve));
   assert(!text(root).includes('上次数据'));
   view.updateActive({},'local','thread','relay');
   assert.match(text(root),/当前中转 · Bridge/);
   assert(!text(root).includes('codex2 · 当前'));
 }finally{dispose()}
 assert.equal(subscribers.size,0);
 const stop=view.watch(scope,rpc,'desktop_account_2',()=>{});
 await new Promise(resolve=>setImmediate(resolve));
 reads.length=0;
 emit(['rate-limit-status']);
 assert.deepEqual(reads,['desktop_account_2']);
 stop();
 assert.equal(subscribers.size,0);
 console.log('quota panel and native refresh passed');
}
quotas().catch(error=>{console.error(error);process.exitCode=1});

async function setupDialog(){
 for(const [index,kind] of [[4,'relay'],[5,'account']]){
   let selected;
   const crypto=require('node:crypto');
   const keys=crypto.generateKeyPairSync('rsa',{modulusLength:2048});
   api.choose(()=>assert.fail('unexpected chat'),async (value,data)=>{
     if(value==='relayKey')return {key:keys.publicKey.export({format:'der',type:'spki'}).toString('base64')};
     if(value==='relayModels'){
       assert(!JSON.stringify(data).includes('dummy-secret'));
       return {models:['first','test']};
     }
     if(value==='saveRelay'){
       assert.equal(data.model,'test');
       assert(!JSON.stringify(data).includes('dummy-secret'));
       assert.equal(crypto.privateDecrypt({key:keys.privateKey,oaepHash:'sha256'},Buffer.from(data.sealed,'base64')).toString(),'dummy-secret');
       selected='relay';return {saved:true};
     }
     selected=value;return {opened:true};
   });
   await body.at(-1).children[index].onclick();
   if(kind==='relay'){
     const dialog=body.at(-1),form=dialog.children[0];
     assert.equal(form.tag,'form');
     const fields=form.children.filter(n=>n.tag==='label').map(n=>n.children[0]);
     assert.equal(fields[2].type,'password');
     fields.slice(0,3).forEach((f,i)=>f.value=['Test','https://example.com/v1','dummy-secret'][i]);
     await fields[2].onchange();
     assert.equal(fields[3].tag,'select');
     assert.equal(fields[3].value,'first');
     assert.equal(fields[3].children.length,2);
     fields[1].oninput();
     assert.equal(fields[3].children.length,0);
     await form.onsubmit({preventDefault(){}});
     assert.equal(fields[3].value,'first');
     fields[3].value='test';
     await form.onsubmit({preventDefault(){}});
     assert.equal(fields[2].value,'');
     dialog.close();
   }
   assert.equal(selected,kind);
   assert.equal(api.current(),null);
 }
 console.log('setup buttons passed');
}

async function draftModels(){
 const c={...ctx};c.window=c;
 const channels=[{id:'desktop_account_2',name:'codex2',account:true,model:'original'}];
 vm.runInNewContext(fs.readFileSync(require('path').join(__dirname,'picker.js'),'utf8').replace('__CHANNELS__',JSON.stringify(channels)),c);
 const picker=c.__desktopChannels;
 for(const id of ['first','second']){
   picker.choose(()=>picker.bind(id));
   body.at(-1).children[1].onclick();
 }
 const rpc={V:()=>({sendRequest:async(method,p)=>{
   assert.equal(method,'model/list');assert.equal(p.modelProvider,'desktop_account_2');
   assert.equal(p.includeHidden,true);
   return p.cursor?{data:[{model:'next'}]}:{data:[{model:'hidden',hidden:true},{model:'original'}],nextCursor:'more'};
 }})};
 const rows=await picker.accountModels(channels[0].id,{},rpc);
 assert.deepEqual(Array.from(rows,r=>r.model),['hidden','original','next']);
 assert.equal(rows[0].hidden,false);
 const choice=picker.draft('first');
 picker.rememberModel('first',choice,'hidden');
 picker.rememberModel('first',choice,'stale');
 const first=picker.apply('first',params,'local');
 assert.equal(first.config.model_provider,'desktop_account_2');
 assert.equal(first.config.model,'hidden');
 assert.equal(first.collaborationMode.settings.model,'hidden');
 assert.equal(picker.draft('second').model,'original');
 console.log('draft model selection passed');
}
setupDialog().then(draftModels).catch(error=>{console.error(error);process.exitCode=1});
