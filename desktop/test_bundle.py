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

def between(text, left, right):
    return text.split(left,1)[1].split(right,1)[0]

draft = between(sidebar,'let v=null==t?void 0:{chatGptProjectId:t,sidebarProjectChat:!0};','if(null==g&&"chatgpt"')
picker = between(local,'function e3(props){','function OriginalLocalPicker')
assert 'eu=window.__desktopChannels?.apply(J,i,t)??i,ec,ed=' in start
assert 'customModel(ng)' in local
assert 'window.__desktopChannels?.bind(draftId)' in start
assert 'window.__desktopChannels?.finish(J)' in start
script = """
const assert=require('node:assert/strict');
for(const model of ['account-model','relay-model']){
 const choice={id:model,model};
 const window={__desktopChannels:{current:()=>choice,draft:id=>id===42?choice:null}};
 const l={startNewConversation:(_,opts)=>opts,jsx:(_,props)=>props};
 const y={useSyncExternalStore:(_,get)=>get()},i={g:()=>({value:{kind:'local',clientThreadId:42}})},eC={};
 const h={l(){}},g=null,e={};
 const draft=(()=>{DRAFT})();
 assert.equal(draft.codexAppMode,'codex');
 assert.equal(draft.prefillLocalExecution,true);
 assert.equal(draft.activeProject,undefined);
 const picker=function(props){PICKER;
 assert.equal(picker({}).children,model);
 }
"""
script=script.replace('DRAFT',draft).replace('PICKER',picker)
subprocess.run([node], input=script,text=True,check=True)
print('desktop bundle tests passed')
