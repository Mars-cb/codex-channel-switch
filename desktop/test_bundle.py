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
    chunk('369764')
    start = chunk('509236')

def between(text, left, right):
    return text.split(left,1)[1].split(right,1)[0]

draft = between(sidebar,'let v=null==t?void 0:{chatGptProjectId:t,sidebarProjectChat:!0};','if(null==g&&"chatgpt"')
picker = between(local,'function e3(props){','function OriginalLocalPicker')
request = between(start,'if(__channel){\n        if(A.method','let r={...A.options,onOutcomeUnknown:n};w=')
turn = between(start,'if(__choice){\n        if(el.modelProvider','let ev=iq(el,W)')
script = """
const assert=require('node:assert/strict');
for(const model of ['account-model','relay-model']){
 const choice={id:model,model};
 const window={__desktopChannels:{current:()=>choice}};
 const l={startNewConversation:(_,opts)=>opts,jsx:(_,props)=>props};
 const y={useSyncExternalStore:(_,get)=>get()},i={g:()=>({value:{kind:'local'}})},eC={};
 const h={l(){}},g=null,e={};
 const draft=(()=>{DRAFT})();
 assert.equal(draft.codexAppMode,'codex');
 assert.equal(draft.prefillLocalExecution,true);
 assert.equal(draft.activeProject,undefined);
 const picker=function(props){PICKER;
 assert.equal(picker({}).children,model);
 const __channel=choice,__choice=choice,A={method:'thread/start',request:{cwd:'/project',model:'stale'}};
 if(__channel){if(A.methodREQUEST
 assert.equal(A.request.modelProvider,choice.id);
 assert.equal(A.request.model,model);
 assert.equal(A.request.cwd,'/project');
 const el=A.request;
 let F={settings:{model:'stale',reasoning_effort:'medium'}};
 if(__choice){if(el.modelProviderTURN
 assert.equal(F.settings.model,model);
 assert.equal(F.settings.reasoning_effort,'medium');
}
"""
for key,value in [('DRAFT',draft),('PICKER',picker),('REQUEST',request),('TURN',turn)]:
    script=script.replace(key,value)
subprocess.run([node], input=script,text=True,check=True)
print('desktop bundle tests passed')
