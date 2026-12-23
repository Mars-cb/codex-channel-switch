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
def active(config):
    return config.get('model_provider','openai')
def one(s,a,b):
    if s.count(a)!=1:raise RuntimeError('Unsupported desktop bundle: '+a[:45])
    return s.replace(a,b)
def patch_side(s,items):
    config=tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    picker=(ROOT/'picker.js').read_text().replace('__CHANNELS__',json.dumps(items,ensure_ascii=True)).replace('__DEFAULT_CHANNEL__',json.dumps(active(config),ensure_ascii=True))
    s=one(s,'t=()=>eX.j(w,{sidebarMode:_})','t=()=>window.__desktopChannels.choose(()=>eX.j(w,{sidebarMode:_}))')
    return picker+'\n'+s
def install_proxy(resources):
    target=resources/'codex'
    if target.is_symlink() or target.exists():target.unlink()
    target.write_text((ROOT/'codex_proxy.py').read_text().replace('__CODEX_ORIGINAL__',str(APP/'resources/codex')))
    target.chmod(0o755)
def patch_start(s):
    s=one(s,'try{if(null==C&&(e.cloudThreadPrototype||','const __channel=("local"===this.params.hostId&&"default"===d&&"user"===(e.threadSource??"user")&&"default"===c&&!s.ephemeral&&!e.sideConversation)?window.__desktopChannels?.take():null;try{if(!__channel&&null==C&&(e.cloudThreadPrototype||')
    s=one(s,'let r={...A.options,onOutcomeUnknown:n};w=', '''if(__channel){if(A.method!=="thread/start"||!__channel.model)throw Error("当前会话不支持指定渠道或模型");A.request={...A.request,modelProvider:__channel.id,model:__channel.model,allowProviderModelFallback:false}}else if(A.method==="thread/start"){const providerId=A.request?.modelProvider??window.__desktopChannels?.defaultProviderId;const providerChannel=providerId==="openai"?null:window.__desktopChannels?.modelFor(providerId);if(providerChannel?.model)A.request={...A.request,modelProvider:providerChannel.id,model:providerChannel.model,allowProviderModelFallback:false}}let r={...A.options,onOutcomeUnknown:n};w=''')
    s=one(s,'let{request:s,promise:u}=this.createRequest(e,t,n,i),c={', '''let{request:s,promise:u}=this.createRequest(e,t,n,i);if("thread/start"===e){const providerId=t?.modelProvider??window.__desktopChannels?.defaultProviderId;const providerChannel=providerId==="openai"?null:window.__desktopChannels?.modelFor(providerId);if(providerChannel?.model)t={...t,modelProvider:providerChannel.id,model:providerChannel.model,allowProviderModelFallback:false}}if("model/list"===e){const providerId=window.__desktopChannels?.selectedProvider?.()??t?.modelProvider??window.__desktopChannels?.defaultProviderId;const providerChannel=providerId==="openai"?null:window.__desktopChannels?.modelFor(providerId);if(providerChannel?.model)u=u.then(result=>{const first=Array.isArray(result?.data)?result.data[0]:null;if(!first)return result;return {...result,data:[{...first,id:providerChannel.model,model:providerChannel.model,displayName:providerChannel.model,description:"Provider default model",hidden:false,isDefault:true}],nextCursor:null}});}
const c={''')
    return s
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
        install_proxy(resources)
        if (RUN/'stamp').exists() and (RUN/'stamp').read_text()==stamp and (resources/'webview.asar').exists() and (RUN/'ChatGPT').exists():return
        with ASAR.open('rb') as f:
            _,old,_,n=struct.unpack('<4I',f.read(16));header=json.loads(f.read(n));base=8+old
            files=header['files']['webview']['files']['assets']['files']['async']['files']
            patches=[]
            for prefix,func in [('116919.',lambda s:patch_side(s,items)),('509236.',patch_start)]:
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
