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
 api.choose(()=>{assert.equal(api.current().id,id);count++});api.choose(()=>count++);
 assert.equal(body.length,1);
 body[0].children[i+1].onclick();
 assert.equal(count,i+1);
 const channel=api.take();assert.equal(channel.id,id);assert.equal(channel.model,id+'-model');assert.equal(api.take(),undefined);
}
api.choose(()=>count++);body[0].children.at(-1).onclick();assert.equal(count,3);
api.choose(()=>count++);body[0].children[2].onclick();ctx.location.pathname='/local/test';ctx.history.pushState();assert.equal(api.take(),undefined);
assert.equal(api.modelFor('relay2').model,'relay2-model');assert.equal(api.defaultProviderId,'openai');
assert.equal(api.selectedProvider(),'openai');
console.log('picker passed');
