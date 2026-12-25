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
    items=[{'id':'openai','name':'codex','model':account}]
    for home in sorted(Path.home().glob('.codex-account[0-9]*')):
        number=home.name.removeprefix('.codex-account')
        if not number.isdecimal() or not (home/'auth.json').is_file():continue
        key='desktop_account_'+number
        if key in config.get('model_providers',{}):raise RuntimeError('Reserved channel: '+key)
        try: model=tomllib.loads((home/'config.toml').read_text()).get('model')
        except (OSError,ValueError): model=None
        items.append(dict(id=key,name='codex'+number,model=model or account,account=True))
    for key,val in config.get('model_providers',{}).items():
        if key=='openai':continue
        model=saved.get(key) or (config.get('model','') if config.get('model_provider')==key else '')
        if not model:raise RuntimeError('渠道 '+key+' 未配置默认模型；请打开渠道面板新增或选择一次。')
        items.append({'id':key,'name':val.get('name') or key,'model':model})
    for path in sorted((ROOT/'relays').glob('*.json')):
        entry=json.loads(path.read_text())
        if any(c['id']==entry['id'] for c in items):raise RuntimeError('Duplicate desktop provider')
        items.append({k:entry[k] for k in ('id','name','model')})
    return items
def one(s,a,b):
    if s.count(a)!=1:raise RuntimeError('Unsupported desktop bundle: '+a[:45])
    return s.replace(a,b)
def patch_side(s,items):
    s=one(s,'eX=n("BSN7")','channelRpc=n("tR6j"),eX=n("BSN7")')
    picker=(ROOT/'picker.js').read_text().replace('__CHANNELS__',json.dumps(items,ensure_ascii=True))
    s=one(s,'t=()=>eX.j(w,{sidebarMode:_})','t=()=>window.__desktopChannels.choose(()=>eX.j(w,{sidebarMode:_}),(kind,data)=>channelRpc.V(w,"local").sendRequest("account/rateLimits/read",{desktopSetup:kind,...data}))')
    # Use the native local draft path without resetting the active project.
    marker='let v=null==t?void 0:{chatGptProjectId:t,sidebarProjectChat:!0};'
    s=one(s,marker,marker+'''if(null==g&&window.__desktopChannels?.current()){
        h.l(e,"new_thread");
        return l.startNewConversation(e,{selectChat:true,freshDraft:true,
            prefillLocalExecution:true,prefillTeam:null,prefillComposerMode:"local",
            codexAppMode:"codex",cloudEnvironmentSelection:"preserve"})
    }''')
    return picker+'\n'+s
def install_proxy(resources,account,accounts):
    target=resources/'codex'
    temp=resources/'codex.next'
    temp.write_text((ROOT/'codex_proxy.py').read_text().replace('#!/usr/bin/env python3.11','#!'+sys.executable).replace('__CODEX_ORIGINAL__',str(APP/'resources/codex')).replace('ACCOUNTS = {}','ACCOUNTS = '+repr(accounts)).replace('FALLBACK = None','FALLBACK = '+repr(account)))
    temp.chmod(0o755)
    os.replace(temp,target)
def patch_quota_menu(s):
    s=one(s,'h=i("K9HU"),p=i("SzJc")','h=i("K9HU"),quotaRpc=i("tR6j"),p=i("SzJc")')
    marker='onCloseAutoFocus:q,triggerButton:M,children:S'
    return one(s,marker,'''onCloseAutoFocus:q,triggerButton:M,
        children:window.__desktopChannels?.multi?(0,t.jsxs)(t.Fragment,{children:[S,
        (0,t.jsx)("div",{ref:window.__desktopChannels?.quotaRef(U,quotaRpc)})]}):S''')

def patch_profile(s):
    s=one(s,'$=n("K9HU"),Q=n("RNdF")','$=n("K9HU"),quotaRpc=n("tR6j"),Q=n("RNdF")')
    marker='let nb=ez,n_=eJ?null:nb,'
    return one(s,marker,'''let nb=ez,n_=eJ?null:window.__desktopChannels?.multi?
        (0,l.jsxs)(l.Fragment,{children:[nb,
        (0,l.jsx)("div",{ref:window.__desktopChannels?.quotaRef(eV,quotaRpc)})]}):nb,''')

def patch_start(s):
    # The renderer owns the draft ID. Carry the choice over IPC in native config.
    marker='function D(e,t,n){l.h(e,{kind:"chat",clientThreadId:e.get(x.R,C.L(e.get,t)),'
    s=one(s,marker,'''function D(e,t,n){const draftId=e.get(x.R,C.L(e.get,t));
        window.__desktopChannels?.bind(draftId);
        l.h(e,{kind:"chat",clientThreadId:draftId,''')
    s=one(s,'eu=i,ec,ed={mode:eu.mode','eu=window.__desktopChannels?.apply(J,i,t)??i,ec,ed={mode:eu.mode')
    # Do not send relay prompts to the default account for automatic titles.
    s=one(s,'C=g.C(e,u,{...i,hostId:t,resolvedConfig:H','C=g.C(e,u,{...eu,hostId:t,resolvedConfig:H')
    marker='onSettled:async n=>{if(G=n,a?.onSettled?.(n),"created"===n.status){'
    return one(s,marker,marker+'window.__desktopChannels?.finish(J);')

def patch_local_picker(s):
    s=one(s,'eC=n("acXn"),eP=n("LqAV")','eC=n("acXn"),draftModelRpc=n("tR6j"),eP=n("LqAV")')
    # t6 is the current thread's provider, not the global default.
    if s.count('t6=u.L(i.W(x.j,t))')!=1:raise RuntimeError('Unsupported model picker provider')
    marker='return tJ&&!l0?(0,l.jsx)(eD.T,{className:'
    s=one(s,marker,'''if(null!=t&&window.__desktopChannels?.customModel(ng,t6))
        return (0,l.jsx)("span",{className:"px-2 text-sm",children:ng});
    '''+marker)
    # Keep the native menu, its selection callback and reasoning controls.
    s=one(s,'ng=tj?.model??','ng=channelDraft?.model??tj?.model??')
    s=one(s,'{data:nS,status:nA,isEnabled:nC,isFetching:nP,refetch:nL}=i.S(eS.z,nI,{enabled:nE}),',
        '{data:nativeData,status:nA,isEnabled:nC,isFetching:nP,refetch:nL}=i.S(eS.z,nI,{enabled:nE}),'
        'nS=channelDraft?{...nativeData,models:channelDraft.models}:nativeData,')
    # The default profile's reserve-only mode must not replace the draft catalog.
    s=one(s,'tv=t5&&!nv','tv=!channelDraft&&t5&&!nv')
    s=one(s,'tx=nk?tw?.filter','tx=!channelDraft&&nk?tw?.filter')
    s=one(s,'let i=()=>{w.I(tE,l,{model:nF','let i=()=>{channelDraft?.remember(e);w.I(tE,l,{model:nF')
    marker='function e3({serviceTierDefaults:e,conversationId:t,hasThreadResumeFailed:n=!1,'
    return one(s,marker,'''function e3(props){
        const context=i.g(eC.P),scope=context.value;
        const choice=y.useSyncExternalStore(cb=>{
            window.addEventListener("desktop-channel-change",cb);
            return ()=>window.removeEventListener("desktop-channel-change",cb)
        },()=>props.conversationId!=null?null:
            window.__desktopChannels?.draft(scope.clientThreadId)??(props.home?window.__desktopChannels?.home():null));
        if(choice&&scope.placement!=="side"&&props.conversationId==null){
            const id=scope.clientThreadId!=null&&window.__desktopChannels.draft(scope.clientThreadId)
                ?scope.clientThreadId:undefined;
            const account=choice.account||choice.id==="openai";
            const cls="rounded-lg px-2 py-1 text-sm hover:bg-token-bg-secondary";
            return (0,l.jsxs)("span",{className:"inline-flex min-w-0 items-center",children:[
                (0,l.jsx)("button",{type:"button",title:"切换账号或中转",className:cls,
                    children:choice.name,onClick:()=>window.__desktopChannels.select(id)}),
                account?(0,l.jsx)(AccountPicker,{original:props,choice,id,context},choice.id)
                    :(0,l.jsx)("span",{className:"px-2 text-sm",title:"中转配置的模型",children:choice.model})
            ]})
        }
        return (0,l.jsx)(OriginalLocalPicker,props)
    }function AccountPicker({original,choice,id,context}){
        const [models,setModels]=y.useState(null);
        const [retry,setRetry]=y.useState(0);
        y.useEffect(()=>{
            let active=true;
            window.__desktopChannels.accountModels(choice.id,context,draftModelRpc).then(
                rows=>{if(active)setModels(rows)},
                ()=>{if(active)setModels([])}
            );
            return ()=>{active=false}
        },[choice.id,context,retry]);
        if(!models)return (0,l.jsx)("span",{children:"正在读取模型…"});
        if(!models.length)return (0,l.jsx)("button",{type:"button",children:"重新读取模型",
            onClick:()=>{setModels(null);setRetry(v=>v+1)}});
        return (0,l.jsx)(OriginalLocalPicker,{...original,channelDraft:{models,model:choice.model,
            remember:model=>window.__desktopChannels.rememberModel(id,choice,model)}})
    }function OriginalLocalPicker({channelDraft,serviceTierDefaults:e,conversationId:t,hasThreadResumeFailed:n=!1,''')

def patch_usage(s):
    # Subscribe to the native thread summary, including after a reload.
    s=one(s,'var eO=n("s4Y9")','var channelSummary=n("Utac").H,eO=n("s4Y9")')
    marker='cW=i.L(l.W(eO.F,iI))'
    s=one(s,marker,marker+''',
        channelThread=i.N(l.W(ib==null?null:channelSummary,ib)),
        channelRelay=m.useSyncExternalStore(cb=>{
            window.addEventListener("desktop-channel-change",cb);
            return ()=>window.removeEventListener("desktop-channel-change",cb)
        },()=>rn==="local"&&!!window.__desktopChannels?.relay(oA.value,ix,lM,channelThread?.modelProvider))''')
    marker=';oM[146]!==il'
    s=one(s,marker,''';
        const quotaId=channelRelay?window.__desktopChannels.provider(oA.value,ix,lM,channelThread?.modelProvider):null;
        const quotaNotice=m.useSyncExternalStore(
            m.useCallback(cb=>window.__desktopChannels?.watch(oA,sH,quotaId,cb)??(()=>{}),[oA,quotaId]),
            ()=>window.__desktopChannels?.exhausted(quotaId)??"");
        m.useEffect(()=>{
            const sync=()=>window.__desktopChannels?.updateActive(oA.value,ix,lM,channelThread?.modelProvider);
            sync();window.addEventListener("desktop-channel-change",sync);
            return ()=>window.removeEventListener("desktop-channel-change",sync)
        },[oA,ix,lM,channelThread?.modelProvider])'''+marker)
    s=one(s,'composerBanners:(0,o.jsx)(aU,{',
        'composerBanners:(0,o.jsxs)(o.Fragment,{children:[quotaNotice&&(0,o.jsx)("div",{role:"status",className:"px-3 py-2 text-sm",children:quotaNotice}),(0,o.jsx)(aU,{')
    s=one(s,'}}),windowsSandboxWarnings:tV,microMiniGame:', '}})]}),windowsSandboxWarnings:tV,microMiniGame:')
    s=one(s,'o1,cW?.reached&&"provider-limit"',
        '(window.__desktopChannels?.reasons(o1,channelRelay)??o1),cW?.reached&&"provider-limit"')
    s=one(s,'(aU,{providerUsageNotice:cW','(aU,{channelRelay,providerUsageNotice:cW')
    # Keep both hooks unconditional. Only scope their results to account chats.
    s=one(s,'I=q.y(eT.Q),C=q.y(n6.U)',
        'accountRate=q.y(eT.Q),accountBlocked=q.y(n6.U),I=e.channelRelay?null:accountRate,C=!e.channelRelay&&accountBlocked')
    s=one(s,'mergedHomeUsage:nZ.P(G,z)',
        'mergedHomeUsage:e.channelRelay?null:nZ.P(G,z)')
    s=one(s,'showLunaReserveNotice:R.showLunaReserveNotice',
        'showLunaReserveNotice:!e.channelRelay&&R.showLunaReserveNotice')
    return one(s,'}({hostId:E.hostId,selectedModel:F})',
        '}({hostId:E.hostId,selectedModel:F,channelRelay:e.channelRelay})')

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
        install_proxy(resources,items[0]['model'],{c['id']:c['model'] for c in items if c.get('account')})
        if (RUN/'stamp').exists() and (RUN/'stamp').read_text()==stamp and (resources/'webview.asar').exists() and (RUN/'ChatGPT').exists():return
        with ASAR.open('rb') as f:
            _,old,_,n=struct.unpack('<4I',f.read(16));header=json.loads(f.read(n));base=8+old
            files=header['files']['webview']['files']['assets']['files']['async']['files']
            patches=[]
            for prefix,func in [('116919.',lambda s:patch_side(s,items)),('509236.',patch_start),('122011.',patch_local_picker),('647747.',patch_usage),('953660.',patch_quota_menu),('494065.',patch_profile)]:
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
