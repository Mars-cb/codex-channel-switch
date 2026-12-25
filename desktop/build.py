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
        items.append(dict(id=key,name=val.get('name') or key,removable=bool(val.get('base_url')),
                          isDefault=config.get('model_provider')==key))
    for path in sorted((ROOT/'relays').glob('*.json')):
        entry=json.loads(path.read_text())
        if any(c['id']==entry['id'] for c in items):raise RuntimeError('Duplicate desktop provider')
        items.append(dict(id=entry['id'],name=entry['name'],removable=True,preferredModel=entry.get('model')))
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
    # Scope the official model query and its cache to the selected draft provider.
    s=one(s,'teamCatalog:l,conversationId:s},{get:c,queryClient:m,scope:g}',
        'teamCatalog:l,conversationId:s,desktopProvider:channelProvider},{get:c,queryClient:m,scope:g}')
    s=one(s,'E=null==s||null!=l||h.C(r)?void 0:function(e,t)',
        'E=channelProvider??(null==s||null!=l||h.C(r)?void 0:function(e,t)')
    s=one(s,'}(c,{hostId:r,threadId:s}),O=f.c(v,E)','}(c,{hostId:r,threadId:s})),O=f.c(v,E)')
    # Local thread summaries can briefly report openai before the account alias arrives.
    s=one(s,'H=e=>k.o(r,t,e,j?G??"unavailable":void 0,E);return{queryKey:',
        'accountThread=r==="local"&&null==l&&s!=null?s:null,'
        'H=e=>k.o(r,t,e,j?G??"unavailable":void 0,E);return{queryKey:')
    s=one(s,'[...H(a),...R?[v?.model_provider]:[],...A.i(D)]',
        '[...H(a),...R?[v?.model_provider]:[],...A.i(D),...(accountThread?[accountThread]:[])]')
    s=one(s,'i.sendRequest("model/list",{modelProvider:E,includeHidden:!0,cursor:l,limit:a??100}',
        'i.sendRequest("model/list",{modelProvider:E,...(accountThread?{desktopThread:accountThread}:{}),includeHidden:!0,cursor:l,limit:a??100}')
    # The renderer owns the draft ID. Carry the choice over IPC in native config.
    marker='function D(e,t,n){l.h(e,{kind:"chat",clientThreadId:e.get(x.R,C.L(e.get,t)),'
    s=one(s,marker,'''function D(e,t,n){const draftId=e.get(x.R,C.L(e.get,t));
        window.__desktopChannels?.bind(draftId);
        l.h(e,{kind:"chat",clientThreadId:draftId,''')
    s=one(s,'eu=i,ec,ed={mode:eu.mode','eu=window.__desktopChannels?.apply(J,i,t)??i,ec,ed={mode:eu.mode')
    # Do not send relay prompts to the default account for automatic titles.
    s=one(s,'C=g.C(e,u,{...i,hostId:t,resolvedConfig:H','C=g.C(e,u,{...eu,hostId:t,resolvedConfig:H')
    marker='onSettled:async n=>{if(G=n,a?.onSettled?.(n),"created"===n.status){'
    return one(s,marker,marker+'window.__desktopChannels?.finish(J,n.conversationId);')

def patch_local_picker(s):
    # Keep native discovery, filtering, default selection and menu for every channel.
    s=one(s,'eS=n("auBd"),eA=n("n4Hy")','eS=n("auBd"),providerState=n("Klvb"),eA=n("n4Hy")')
    s=one(s,'ng=tj?.model??','ng=channelDraft?.model??tj?.model??')
    s=one(s,'{catalog:nI,isEnabled:nE}=eS.W(', '{catalog:nativeCatalog,isEnabled:nE}=eS.W(')
    s=one(s,'{data:nS,status:nA,isEnabled:nC,isFetching:nP,refetch:nL}=i.S(eS.z,nI,{enabled:nE}),',
        'uProvider=u.N(i.W(providerState.j,t)),'
        'threadChoice=y.useSyncExternalStore(cb=>{window.addEventListener("desktop-channel-change",cb);'
        'return ()=>window.removeEventListener("desktop-channel-change",cb)},'
        '()=>window.__desktopChannels?.threadProvider(t)),'
        'catalogProvider=channelDraft?.id??(tV==="local"&&t!=null?threadChoice??(uProvider?.startsWith("desktop_account_")?uProvider:null):null),'
        'nI=y.useMemo(()=>catalogProvider?{...nativeCatalog,desktopProvider:catalogProvider,teamCatalog:null,conversationId:t}:nativeCatalog,'
        '[nativeCatalog,catalogProvider,t]),'
        '{data:nS,status:nA,isEnabled:nC,isFetching:nP,refetch:nL}=i.S(eS.z,nI,{enabled:nE}),')
    s=one(s,'function nj(){return!nP&&','y.useEffect(()=>{if(channelDraft&&!channelDraft.model&&nS?.defaultModel?.model)'
        'channelDraft.remember(nS.models.find(row=>row.model===channelDraft.preferredModel)?.model??'
        'nS.defaultModel.model)},[channelDraft,nS]);function nj(){return!nP&&')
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
            const cls="rounded-lg px-2 py-1 text-sm hover:bg-token-bg-secondary";
            return (0,l.jsxs)("span",{className:"inline-flex min-w-0 items-center",children:[
                (0,l.jsx)("button",{type:"button",title:"切换账号或中转",className:cls,
                    children:choice.name,onClick:()=>window.__desktopChannels.select(id)}),
                (0,l.jsx)(OriginalLocalPicker,{...props,channelDraft:{id:choice.id,model:choice.model,preferredModel:choice.preferredModel,
                    remember:model=>window.__desktopChannels.rememberModel(id,choice,model)}},choice.id)
            ]})
        }
        return (0,l.jsx)(OriginalLocalPicker,props)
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
