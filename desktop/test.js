const fs=require('fs'),vm=require('vm'),assert=require('assert');
let nodes=[],body=[];
function node(tag){
 const obj={tag,style:{},children:[],append(x){this.children.push(x)},remove(){body=body.filter(i=>i!==this)},setAttribute(){},showModal(){this.open=true},close(){this.open=false;this.onclose()}};
 nodes.push(obj);return obj;
}
const ctx={document:{createElement:node,body:{append(n){body.push(n)}},getElementById:id=>body.find(i=>i.id===id)},history:{pushState(){},replaceState(){}},location:{pathname:'/'},addEventListener(){}};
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
