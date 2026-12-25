"""Exercise hooks in the built Linux desktop bundles without sending a turn."""
import json
import struct
import subprocess
import sys
from pathlib import Path

runtime = Path(__file__).parent / 'runtime/resources/webview.asar'
node = sys.argv[1] if len(sys.argv)>1 else 'node'
with runtime.open('rb') as source:
    _, size, _, length = struct.unpack('<4I', source.read(16))
    files = json.loads(source.read(length))['files']['webview']['files']['assets']['files']['async']['files']

    def chunk(prefix):
        [entry] = [v for k,v in files.items() if k.startswith(prefix+'.') and k.endswith('.js')]
        source.seek(8+size+int(entry['offset']))
        data = source.read(entry['size'])
        subprocess.run([node,'--input-type=module','--check'], input=data, check=True)
        return data.decode()

    sidebar = chunk('116919')
    local = chunk('122011')
    assert 'desktop-channel-badge' not in sidebar
    start = chunk('509236')
    composer = chunk('647747')
    for part in ['953660','494065']:
        assert 'ref:window.__desktopChannels?.quotaRef' in chunk(part)
    assert 'children:[S,\n        (0,t.jsx)("div",{ref:window.__desktopChannels?.quotaRef(U,quotaRpc)' in chunk('953660')
    assert 'children:[nb,\n        (0,l.jsx)("div",{ref:window.__desktopChannels?.quotaRef(eV,quotaRpc)' in chunk('494065')
    assert 'quotaRef(U,quotaRpc)' in chunk('953660')
    assert 'quotaRef(eV,quotaRpc)' in chunk('494065')
    assert '__desktopQuotaRead' not in start
    assert 'updateActive(oA.value' in composer

def between(text, left, right):
    return text.split(left,1)[1].split(right,1)[0]

draft = between(sidebar,'let v=null==t?void 0:{chatGptProjectId:t,sidebarProjectChat:!0};','if(null==g&&"chatgpt"')
picker = between(local,'function e3(props){','function OriginalLocalPicker')
assert 'eu=window.__desktopChannels?.apply(J,i,t)??i,ec,ed=' in start
assert 'customModel(ng,t6)' not in local
assert 'desktopProvider:catalogProvider' in local and 'channelDraft.remember(nS.models.find' in local
assert 'E=channelProvider??' in start
assert 'model/list' not in Path(__file__).with_name('picker.js').read_text()
assert 'window.__desktopChannels?.bind(draftId)' in start
assert 'window.__desktopChannels?.finish(J,n.conversationId)' in start
script = """
const assert=require('node:assert/strict');
for(const model of ['openai','desktop_account_2','relay-model']){
 const choice={id:model,model,name:model,account:model==='desktop_account_2'};let clicked;const draftModelRpc={};
 const window={__desktopChannels:{select:id=>clicked=['account',id],current:()=>choice,draft:id=>id===42?choice:null}};
 const l={startNewConversation:(_,opts)=>opts,jsxs:(_,props)=>props,jsx:(type,props)=>({type,...props})};
 const OriginalLocalPicker=()=>{};const y={useEffect(){},useState:()=>[[choice]],useSyncExternalStore:(_,get)=>get()},i={g:()=>({value:{kind:'local',clientThreadId:42}})},eC={};
 const h={l(){}},g=null,e={};
 const draft=(()=>{DRAFT})();
 assert.equal(draft.codexAppMode,'codex');
 assert.equal(draft.prefillLocalExecution,true);
 assert.equal(draft.activeProject,undefined);
 function picker(props){PICKER;
 const [account,selector]=picker({}).children;
 account.onClick();assert.deepEqual(clicked,['account',42]);
 assert.equal(selector.type,OriginalLocalPicker);
 assert.equal(selector.channelDraft.id,model);
 assert.equal(selector.channelDraft.model,model);
 assert(!selector.onClick);
 }
"""
script=script.replace('DRAFT',draft).replace('PICKER',picker)
subprocess.run([node], input=script,text=True,check=True)
print('desktop bundle tests passed')

assert 'channelSummary=n("Utac").H' in composer
assert 'channelThread=i.N(l.W(ib==null?null:channelSummary,ib))' in composer
assert 'channelRelay:e.channelRelay' in composer
assert 'mergedHomeUsage:e.channelRelay?null:nZ.P(G,z)' in composer
assert 'showLunaReserveNotice:!e.channelRelay&&R.showLunaReserveNotice' in composer
assert 'channelRelay,providerUsageNotice:cW' in composer
assert 'sendBlocked:H||f?.reached===!0' in composer
relay=between(composer,'channelRelay=m.useSyncExternalStore(',');\n        const quotaId')
rate=between(composer,'accountRate=q.y(eT.Q),',',S=h??null')
reasons=between(composer,'t_=[sL&&"creating-page",',',null!=aV')
test="""
const assert=require('node:assert/strict'),window={};
PICKER_CODE
const api=window.__desktopChannels,ix='local',rn='local',oA={value:{}},lM='thread';
const o1='usage-limit,reserve-limit,read-only-ssh-chat',q={y:()=>true},n6={},accountRate={};
for(const [modelProvider,expected] of [['relay',true],['openai',false],[undefined,false]]){
 const channelThread={modelProvider},channelRelay=((subscribe,read)=>read())(RELAY);
 assert.equal(channelRelay,expected);
 const e={channelRelay},RATE;
 assert.equal(C,!expected);
 assert.equal(I,expected?null:accountRate);
 const cW={reached:true};
 assert.deepEqual([REASONS],[expected?'read-only-ssh-chat':o1,'provider-limit']);
}
"""
stub=Path(__file__).with_name('picker.js').read_text().replace('__CHANNELS__',
    '[{"id":"openai","model":"same"},{"id":"desktop_account_2","model":"same","account":true},{"id":"relay","model":"same"}]')
test=test.replace('PICKER_CODE',stub).replace('RELAY',relay).replace('RATE',rate).replace('REASONS',reasons)
subprocess.run([node],input=test,text=True,check=True)
print('provider quota isolation passed')

# Execute the native query factory with a local transport double.
catalog = between(start.split('auBd:(function', 1)[1], 'D=i.O(E.u,', ',{key:e=>JSON.stringify(e)})')
script = """
const assert=require('node:assert/strict');
let last;const f={c:()=>false},d={D:1},I={},C={},b={},A={i:()=>[]},k={o:(...args)=>args},
 S={D:{}},P={},w={},N={},M={},o={b:()=>false},x={},u={V:()=>({sendRequest:async(method,p)=>{
 assert.equal(method,'model/list');last=p;return {data:[p.modelProvider]};
}})};
const factory=CATALOG;
const keys=new Set();
(async()=>{
 for(const provider of ['openai','desktop_account_2','desktop_relay_local']){
  const query=factory({hostId:'local',desktopProvider:provider,enabledReasoningEfforts:[]},
   {get:key=>key===1?['local']:{},queryClient:{getQueryData:()=>null}});
  const result=await query.queryFn({signal:{throwIfAborted(){}},queryKey:query.queryKey});
  assert.deepEqual(result.data,[provider]);
  keys.add(JSON.stringify(query.queryKey));
 }
 assert.equal(keys.size,3);
 for(const conversationId of ['main','second']){
  const query=factory({hostId:'local',desktopProvider:'openai',conversationId,enabledReasoningEfforts:[]},
   {get:key=>key===1?['local']:{},queryClient:{getQueryData:()=>null}});
  await query.queryFn({signal:{throwIfAborted(){}},queryKey:query.queryKey});
  assert.equal(last.desktopThread,conversationId);
  keys.add(JSON.stringify(query.queryKey));
 }
 assert.equal(keys.size,5);
 console.log('native model query routing passed');
})().catch(e=>{console.error(e);process.exitCode=1});
"""
subprocess.run([node],input=script.replace('CATALOG',catalog),text=True,check=True)

# Do not override the native selection or use a stale local preference.
effect = between(local, 'y.useEffect(()=>{if(channelDraft', '},[channelDraft,nS]);function nj()')
script = '''
const assert=require('node:assert/strict');
function initial(preferredModel,model){
 let selected=model;
 const channelDraft={preferredModel,model,remember:m=>selected=m};
 const nS={models:[{model:'supported'}],defaultModel:{model:'default'}};
 if(channelDraftEFFECT
 return selected;
}
assert.equal(initial('supported'),'supported');
assert.equal(initial('old'),'default');
assert.equal(initial(undefined),'default');
assert.equal(initial('supported','manual'),'manual');
'''
subprocess.run([node],input=script.replace('EFFECT',effect),text=True,check=True)
