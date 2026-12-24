from pathlib import Path
import os,sys,json,hashlib,struct,tomllib,shutil,fcntl,tempfile
ROOT=Path(__file__).resolve().parent
APP=Path.home()/'.local/opt/chatgpt/usr/lib/chatgpt'
ASAR=APP/'resources/webview.asar'
RUN=ROOT/'runtime'
MODELS=Path.home()/'.codex/channel-switch.json'
def sha(data):return hashlib.sha256(data).hexdigest()
def channels():
    config=tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    try:saved=json.loads(MODELS.read_text())
    except (OSError,ValueError):saved={}
    if not isinstance(saved,dict):saved={}
    account=saved.get('openai') or (config.get('model','') if config.get('model_provider','openai')=='openai' else '')
    if not account:
        try:
            cache=json.loads((Path.home()/'.codex/models_cache.json').read_text())
            account=next(m['slug'] for m in cache.get('models',[]) if m.get('visibility')=='list')
        except (OSError,ValueError,StopIteration,KeyError,TypeError):account=''
    items=[{'id':'openai','name':'Codex 账户','model':account}]
    for key,val in config.get('model_providers',{}).items():
        if key=='openai':continue
        model=saved.get(key) or (config.get('model','') if config.get('model_provider')==key else '')
        if not model:raise RuntimeError('渠道 '+key+' 未配置默认模型；请打开渠道面板新增或选择一次。')
        items.append({'id':key,'name':val.get('name') or key,'model':model})
    return items
def one(s,a,b):
    if s.count(a)!=1:raise RuntimeError('Unsupported desktop bundle: '+a[:45])
    return s.replace(a,b)
def patch_side(s,items):
    picker=(ROOT/'picker.js').read_text().replace('__CHANNELS__',json.dumps(items,ensure_ascii=True)).replace('__DEFAULT_CHANNEL__',json.dumps('openai'))
    s=one(s,'t=()=>eX.j(w,{sidebarMode:_})','t=()=>window.__desktopChannels.choose(()=>eX.j(w,{sidebarMode:_}))')
    # Use the native local draft path without resetting the active project.
    marker='let v=null==t?void 0:{chatGptProjectId:t,sidebarProjectChat:!0};'
    s=one(s,marker,marker+'''if(null==g&&window.__desktopChannels?.current()){
        h.l(e,"new_thread");
        return l.startNewConversation(e,{selectChat:true,freshDraft:true,
            prefillLocalExecution:true,prefillTeam:null,prefillComposerMode:"local",
            codexAppMode:"codex",cloudEnvironmentSelection:"preserve"})
    }''')
    return picker+'\n'+s
def install_proxy(resources,account):
    target=resources/'codex'
    temp=resources/'codex.next'
    temp.write_text((ROOT/'codex_proxy.py').read_text().replace('__CODEX_ORIGINAL__',str(APP/'resources/codex')).replace('FALLBACK = None','FALLBACK = '+repr(account)))
    temp.chmod(0o755)
    os.replace(temp,target)
def patch_start(s):
    # Snapshot the choice before the native draft transitions to a pending route.
    marker='return Promise.race([(async()=>{var m;let{input:y,cwd:O,workspaceRoots:P'
    s=one(s,marker,'const __draftChoice=window.__desktopChannels?.current();'+marker)
    s=one(s,'threadCreation.createConversation(ee,a,','threadCreation.createConversation({...ee,__draftChoice},a,')
    marker='async createConversation(e,t,n,r,i,a,o,l){'
    s=one(s,marker,marker+'''const __channel=("local"===this.params.hostId&&
        "default"===(e.threadStartKind??"default")&&"user"===(e.threadSource??"user")&&
        "default"===(e.mode??"default")&&!e.sideConversation)?e.__draftChoice:null;
        if(__channel&&window.__desktopChannels?.current()===__channel)window.__desktopChannels.take();
        if(__channel&&e.collaborationMode)e={...e,collaborationMode:{...e.collaborationMode,
            settings:{...e.collaborationMode.settings,model:__channel.model}}};
    ''')
    s=one(s,'try{if(null==C&&(e.cloudThreadPrototype||','try{if(!__channel&&null==C&&(e.cloudThreadPrototype||')
    marker='let r={...A.options,onOutcomeUnknown:n};w='
    s=one(s,marker,'''if(__channel){
        if(A.method!=="thread/start"||!__channel.model)throw Error("当前会话不支持指定渠道或模型");
        A.request={...A.request,modelProvider:__channel.id,model:__channel.model,allowProviderModelFallback:false}
    }'''+marker)
    s=one(s,'conversationResponse:k,effectiveCwd:N','conversationResponse:k,channelChoice:__channel,effectiveCwd:N')
    s=one(s,'conversationResponse:el,effectiveCwd:es','conversationResponse:el,channelChoice:__choice,effectiveCwd:es')
    marker='let ev=iq(el,W)'
    return one(s,marker,'''if(__choice){
        if(el.modelProvider!==__choice.id||el.model!==__choice.model)throw Error("渠道或模型不匹配，未发送消息");
        if(F)F={...F,settings:{...F.settings,model:__choice.model}}
    }'''+marker)

def patch_picker(s):
    marker='function lp(e){var l,t,s,c,f;'
    return one(s,marker,'''function lp(e){
        const channel=E.useSyncExternalStore(cb=>{
            window.addEventListener("desktop-channel-change",cb);
            return ()=>window.removeEventListener("desktop-channel-change",cb)
        },()=>window.__desktopChannels?.current());
        if(channel&&e.conversationId==null&&!e.isTppConversation)
            return (0,n.jsx)("button",{type:"button",title:channel.name+" · 重新选择渠道",
                className:"rounded-lg px-2 py-1 text-sm",children:channel.model,
                onClick:()=>window.__desktopChannels.choose(()=>{})});
        return (0,n.jsx)(DesktopOriginalPicker,e)
    }function DesktopOriginalPicker(e){var l,t,s,c,f;''')

def patch_local_picker(s):
    marker='function e3({serviceTierDefaults:e,conversationId:t,hasThreadResumeFailed:n=!1,'
    return one(s,marker,'''function e3(props){
        const choice=y.useSyncExternalStore(cb=>{
            window.addEventListener("desktop-channel-change",cb);
            return ()=>window.removeEventListener("desktop-channel-change",cb)
        },()=>window.__desktopChannels?.current());
        const scope=i.g(eC.P).value;
        if(choice&&scope.kind==="local"&&scope.placement!=="side"&&props.conversationId==null)
            return (0,l.jsx)("button",{type:"button",title:choice.name+" · 重新选择渠道",
                className:"rounded-lg px-2 py-1 text-sm",children:choice.model,
                onClick:()=>window.__desktopChannels.choose(()=>{})});
        return (0,l.jsx)(OriginalLocalPicker,props)
    }function OriginalLocalPicker({serviceTierDefaults:e,conversationId:t,hasThreadResumeFailed:n=!1,''')

def build():
    items=channels()
    source=ASAR.stat()
    stamp=sha(str((source.st_ino,source.st_mtime_ns,source.st_size,items)).encode()+Path(__file__).read_bytes()+(ROOT/'picker.js').read_bytes()+(ROOT/'codex_proxy.py').read_bytes())
    RUN.mkdir(exist_ok=True,mode=0o700)
    with (ROOT/'build.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        resources=RUN/'resources';resources.mkdir(exist_ok=True)
        for src,dst in [(APP,RUN),(APP/'resources',resources)]:
            for p in src.iterdir():
                if p.name in ('resources','webview.asar','app.asar','ChatGPT'):continue
                link=dst/p.name
                if not link.is_symlink() and not link.exists():link.symlink_to(p)
        install_proxy(resources,items[0]['model'])
        if (RUN/'stamp').exists() and (RUN/'stamp').read_text()==stamp and (resources/'webview.asar').exists() and (RUN/'ChatGPT').exists():return
        with ASAR.open('rb') as f:
            _,old,_,n=struct.unpack('<4I',f.read(16));header=json.loads(f.read(n));base=8+old
            files=header['files']['webview']['files']['assets']['files']['async']['files']
            patches=[]
            for prefix,func in [('116919.',lambda s:patch_side(s,items)),('509236.',patch_start),('369764.',patch_picker),('122011.',patch_local_picker)]:
                [v]=[v for k,v in files.items() if k.startswith(prefix) and k.endswith('.js')]
                f.seek(base+int(v['offset']));data=f.read(v['size'])
                assert sha(data)==v['integrity']['hash']
                data=func(data.decode()).encode()
                v.update(offset=str(source.st_size-base+sum(map(len,patches))),size=len(data))
                block=v['integrity']['blockSize']
                v['integrity'].update(hash=sha(data),blocks=[sha(data[i:i+block]) for i in range(0,len(data),block)])
                patches.append(data)
            raw=json.dumps(header,separators=(',',':'),ensure_ascii=False).encode()
            pad=b'\0'*(-len(raw)%4);length=len(raw)+len(pad)
            with tempfile.NamedTemporaryFile(dir=resources,delete=False) as out:
                out.write(struct.pack('<4I',4,length+8,length+4,len(raw))+raw+pad)
                f.seek(base);shutil.copyfileobj(f,out,1024*1024)
                for data in patches:out.write(data)
            os.replace(out.name,resources/'webview.asar')
        shutil.copy2(APP/'resources/app.asar',resources/'app.next')
        os.replace(resources/'app.next',resources/'app.asar')
        shutil.copy2(APP/'ChatGPT',RUN/'ChatGPT.next')
        os.replace(RUN/'ChatGPT.next',RUN/'ChatGPT')
        (RUN/'stamp').write_text(stamp)
if __name__=='__main__':build()
