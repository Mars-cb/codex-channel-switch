const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const page = fs.readFileSync(__dirname + '/desktop.html','utf8');
assert(!page.includes('id="model"'));
const element = () => ({
  reset(){}, children: [], value: '', focus(){}, append(child){this.children.push(child)},
  replaceChildren(){this.children=[]}
});
const nodes = Object.fromEntries([...page.matchAll(/id="(\w+)"/g)].map(m=>[m[1],element()]));
let listener;
const calls=[];
const providers=[{id:'openai',name:'codex'},{id:'demo',name:'Demo',removable:true}];
const parent={
  postMessage({id,params,method}){
    if(!id)return;
    let data={};
    if(method==='tools/call'){
      calls.push(params);
      if(params.name==='channel_list')data={providers};
      if(params.name==='channel_new_chat')data={message:'ok',url:'codex://threads/demo'};
      if(params.arguments.action==='relayInfo')data={url:'https://example.org'};
      if(params.arguments.action==='saveRelay')data={saved:true};
      if(params.arguments.action==='deleteRelay'){
        assert.equal(params.arguments.id,'demo');
        providers.pop();
        data={deleted:true};
      }
    }
    listener({source:parent,data:{jsonrpc:'2.0',id,result:{structuredContent:data}}});
  }
};
vm.runInNewContext(page.split('<script>')[1].split('</script>')[0],{
  window:{parent,addEventListener(_,fn){listener=fn}},
  document:{getElementById:id=>nodes[id],createElement:element,querySelectorAll:()=>[]},
  setTimeout(){}
});
setImmediate(async()=>{
  const [account,relay]=nodes.list.children;
  assert.equal(account.children.length,1);
  await account.children[0].onclick();
  assert.equal(calls.at(-1).name,'channel_new_chat');
  assert.equal(calls.at(-1).arguments.provider,'openai');
  assert(!('model' in calls.at(-1).arguments));
  relay.children[2].onclick();
  nodes.cancel.onclick();
  assert.equal(calls.length,2);
  await relay.children[1].onclick();
  assert.equal(nodes.url.value,'https://example.org');
  assert.equal(nodes.secret.value,'');
  nodes.name.value='edited';
  nodes.form.onsubmit({preventDefault(){}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(calls.at(-2).arguments.id,'demo');
  assert.equal(calls.at(-2).arguments.sealed,'');
  relay.children[2].onclick();
  await nodes.remove.onclick();
  assert.equal(nodes.list.children.length,1);
  console.log('plugin panel interaction passed');
});
