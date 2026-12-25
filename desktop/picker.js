;(()=>{
  const channels=__CHANNELS__;
  let pending=null, dialog=null;
  const drafts=new Map();
  let homeId;
  const threads=new Map();
  function changed(){window.dispatchEvent(new Event("desktop-channel-change"))}
  function clear(){
    const notify=!!pending;
    pending=null;

    if(notify)changed();
  }
  async function sealKey(key,secret){
    const bytes=Uint8Array.from(atob(key),c=>c.charCodeAt(0));
    const publicKey=await crypto.subtle.importKey('spki',bytes,{name:'RSA-OAEP',hash:'SHA-256'},false,['encrypt']);
    const encrypted=await crypto.subtle.encrypt({name:'RSA-OAEP'},publicKey,new TextEncoder().encode(secret));
    return btoa(String.fromCharCode(...new Uint8Array(encrypted)));
  }
  function relayForm(node,setup,next){
    node.replaceChildren();
    node.setAttribute('aria-label','添加中转服务');
    node.style.width='min(430px,90vw)';
    const form=textNode(node,'form','','display:grid;gap:12px');
    textNode(form,'h2','添加中转服务','font-size:17px;font-weight:600;margin:0');
    const fields=[];
    for(const [name,placeholder] of [['服务名称','我的中转'],['Responses API 基础地址','https://example.com/v1'],['模型名','服务支持的模型'],['API Key','输入密钥']]){
      const label=textNode(form,'label',name,'font-size:13px;font-weight:500');
      const input=textNode(label,'input','','display:block;width:100%;box-sizing:border-box;background:transparent;color:inherit;font:inherit;padding:9px 11px;margin-top:5px;border-radius:9px;border:1px solid #8886');
      input.type=fields.length===3?'password':fields.length===1?'url':'text';
      input.placeholder=placeholder;input.required=true;input.autocomplete='off';input.spellcheck=false;
      fields.push(input);
    }
    const status=textNode(form,'p','请确认地址可信。密钥以明文保存在本机，仅当前用户可读，终端菜单同步可用。','font-size:12px;opacity:.8;margin:0;line-height:1.6');
    status.setAttribute('role','status');
    const actions=textNode(form,'div','','display:flex;justify-content:flex-end;gap:8px');
    const back=textNode(actions,'button','返回','border-radius:20px;padding:8px 16px;color:inherit;background:transparent;border:1px solid #8885;cursor:pointer');
    const save=textNode(actions,'button','添加服务','border-radius:20px;padding:8px 16px;background:var(--color-text-foreground,CanvasText);color:var(--color-background-surface,Canvas);cursor:pointer');
    back.type='button';save.type='submit';
    back.onclick=()=>{node.close();choose(next,setup)};
    fields[0].focus();
    form.onsubmit=async event=>{
      event.preventDefault();
      if(save.disabled)return;
      const [name,url,model,secret]=fields.map(field=>field.value.trim());
      if(!secret||secret.length>318||!/^[!-~]+$/.test(secret)){status.textContent='请输入有效的 API Key（最多 318 字符）。';return}
      save.disabled=back.disabled=true;
      status.textContent='正在保存…';
      try{
        const {key}=await setup('relayKey');
        const sealed=await sealKey(key,secret);
        if(!node.open)return;
        const result=await setup('saveRelay',{name,url,model,sealed});
        if(!result?.saved){status.textContent=result?.message||'保存失败，请检查输入。';return}
        fields[3].value='';
        node.replaceChildren();
        textNode(node,'p','服务已添加。请完全退出客户端并重新打开，终端下次启动即可选择。');
        textNode(node,'button','完成',back.style.cssText).onclick=()=>node.close();
      }catch{status.textContent='保存失败，请检查客户端扩展和 OpenSSL。'}
      finally{save.disabled=back.disabled=false}
    };
  }
  function choose(next,setup){
    if(dialog?.open)return;
    dialog=document.createElement('dialog');
    dialog.setAttribute('aria-label','选择服务渠道');
    dialog.style.cssText='margin:auto;padding:20px;width:min(370px,90vw);border:1px solid #8885;border-radius:18px;background:var(--color-background-surface,Canvas);color:var(--color-text-foreground,CanvasText);box-shadow:0 12px 64px #0003;max-height:80vh;overflow:auto';
    const title=document.createElement('h2');
    title.textContent='新聊天 · 选择服务渠道';
    title.style.cssText='font-size:16px;font-weight:600;margin-bottom:14px';
    dialog.append(title);
    function button(text,action){
      const b=document.createElement('button');
      b.type='button';b.textContent=text;
      b.style.cssText='display:block;width:100%;padding:10px 12px;text-align:left;border:1px solid #8884;border-radius:10px;margin-top:7px;cursor:pointer;overflow-wrap:anywhere';
      b.onmouseenter=()=>b.style.background='#8882';
      b.onmouseleave=()=>b.style.background='';
      b.onclick=action;dialog.append(b);
    }
    for(const ch of channels)button(ch.name+'  ·  '+ch.model+(ch.account?'':'  ·  '+ch.id),()=>{
      dialog.close();clear();
      pending=ch;
      try{next()}catch(error){clear();throw error}
      clear();
    });
    if(setup)for(const [label,kind] of [['＋ 添加中转服务','relay'],['＋ 添加 Codex 账户','account']]){
      button(label,async()=>{
        try{
          if(kind==='relay')return relayForm(node,setup,next);
          const result=await setup(kind);
          if(!result?.opened)throw Error();
          dialog.close();
        }catch{title.textContent='无法打开设置，请重新启动桌面客户端'}
      });
    }
    button('取消',()=>dialog.close());
    const node=dialog;node.onclose=()=>node.remove();
    document.body.append(node);node.showModal();
  }
  async function selectModel(id,scope,rpc){
    const key=id??homeId,choice=drafts.get(key);
    if(!choice||dialog?.open||!(choice.account||choice.id==='openai'))return;
    const node=dialog=document.createElement('dialog');
    node.setAttribute('aria-label','切换模型');
    node.style.cssText='margin:auto;padding:18px;width:min(360px,90vw);max-height:75vh;overflow:auto;border:1px solid #8885;border-radius:16px;background:var(--color-background-surface,Canvas);color:var(--color-text-foreground,CanvasText)';
    textNode(node,'strong',choice.name+' · 切换模型');
    const list=textNode(node,'div','正在读取模型…','margin:12px 0');
    const close=textNode(node,'button','取消','padding:6px;cursor:pointer');
    close.type='button';close.onclick=()=>node.close();
    node.onclose=()=>node.remove();
    document.body.append(node);node.showModal();
    try{
      const client=rpc.V(scope,'local'),models=new Map();
      let cursor=null;
      do{
        const page=await client.sendRequest('model/list',{modelProvider:choice.id,includeHidden:true,cursor,limit:100});
        if(!node.open)return;
        for(const row of page.data)if(row.model)models.set(row.model,row.displayName||row.model);
        cursor=page.nextCursor;
      }while(cursor);
      list.textContent=models.size?'':'当前账号没有可选模型';
      for(const [model,label] of models){
        const b=textNode(list,'button',(model===choice.model?'✓ ':'')+label,'display:block;text-align:left;width:100%;padding:9px 12px;margin:4px 0;border:1px solid #8884;border-radius:8px;cursor:pointer');
        b.type='button';b.title=model;
        b.onclick=()=>{
          if(drafts.get(key)===choice){
            drafts.set(key,{...choice,model});
            changed();
          }
          node.close();
        };
      }
    }catch{list.textContent='读取模型失败，请检查该账号的登录状态后重试。'}
  }
  const accounts=channels.filter(c=>c.id==='openai'||c.account);
  let active=null;
  const snapshots=new Map(), mounted=new Map();
  function updateActive(scope,host,thread,provider){
    if(scope.placement==='side')return;
    let id=provider;
    if(thread==null){
      const draft=drafts.get(scope.clientThreadId)??(scope.kind==='new'&&scope.entrypoint==='home'?drafts.get(homeId):null);
      id=draft?.id??'openai';
    }
    const next=host==='local'?channels.find(c=>c.id===id):null;
    if(active!==next){active=next;renderAll()}
  }
  function textNode(parent,tag,text,css=''){
    const el=document.createElement(tag);
    el.textContent=text;
    el.style.cssText=css;
    parent.append(el);
    return el;
  }
  const secondary=accounts.filter(account=>account.account&&account.id!=='openai');
  function renderQuota(root){
    root.replaceChildren();
    root.style.cssText='padding:8px 10px;min-width:222px;max-height:32vh;overflow:auto;font-size:12px;line-height:1.5;font-variant-numeric:tabular-nums';
    const title=textNode(root,'div','副账号额度','display:flex;align-items:center;justify-content:space-between;font-weight:600;margin-bottom:5px');
    const refresh=textNode(title,'button','刷新副账号','cursor:pointer;font-size:12px;font-weight:400');
    refresh.type='button';
    refresh.onclick=e=>{e.stopPropagation();loadQuota(mounted.get(root))};
    if(active&&!accounts.includes(active))
      textNode(root,'div','当前中转 · '+active.name,'padding:6px 0;color:var(--color-text-primary);overflow-wrap:anywhere');
    for(const account of secondary){
      const row=textNode(root,'div','','padding:5px 8px;margin:4px 0;border:1px solid transparent;border-radius:9px');
      if(active===account){
        row.style.background='rgba(16,163,127,.10)';
        row.style.borderColor='rgba(16,163,127,.55)';
        row.setAttribute('aria-current','true');
      }
      textNode(row,'strong',account.name+(active===account?' · 当前':''),'font-size:13px');
      const state=snapshots.get(account.id);
      if(state?.windows&&state.error)textNode(row,'div',state.error+' · 上次数据');
      if(!state?.windows){
        textNode(row,'span',state?.error?'  '+state.error:'  读取中…','opacity:.7');
        continue;
      }
      if(state.metered&&!state.windows.length){
        textNode(row,'div','按量计费 · 未提供周期额度','opacity:.75');
        continue;
      }
      for(const [duration,name] of [[300,'5 小时'],[10080,'每周']]){
        const item=state.windows.find(w=>w.windowDurationMins===duration);
        const value=Number.isFinite(item?.usedPercent)?Math.max(0,Math.min(100,100-item.usedPercent)):null;
        const line=textNode(row,'div','','display:grid;grid-template-columns:44px 38px 1fr;align-items:center;gap:4px;margin-top:3px');
        textNode(line,'span',name);
        textNode(line,'b',value==null?'—':Math.round(value)+'%','text-align:right');
        const time=item?.resetsAt;
        const date=Number.isFinite(time)&&time>0?new Date(time*1000):null;
        const reset=date?date.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false})+' 重置':item?'重置时间未知':'暂无数据';
        textNode(line,'span',reset,'text-align:right;opacity:.72;font-size:11px');
      }
    }
  }
  function renderAll(){for(const root of mounted.keys())renderQuota(root)}
  function exhausted(id){
    const state=snapshots.get(id);
    const hit=state?.windows?.find(w=>w.usedPercent>=100&&(!w.resetsAt||w.resetsAt*1000>Date.now()));
    if(!hit)return '';
    const period=hit.windowDurationMins===300?'5 小时':hit.windowDurationMins===10080?'每周':'当前周期';
    return accounts.find(a=>a.id===id).name+' · '+period+'额度已用尽'+
      (hit.resetsAt?'，'+new Date(hit.resetsAt*1000).toLocaleString('zh-CN')+' 重置':'')+
      (state.error?'（上次数据）':'');
  }
  const listeners=new Set();
  // Observe native polling, push and foreground refreshes without starting a timer.
  function observeUsage(scope,refresh){
    const cache=scope.queryClient?.getQueryCache();
    if(!cache)return ()=>{};
    return cache.subscribe(event=>{
      if(event.type!=='updated'||event.action?.type!=='success')return;
      const key=event.query.queryKey;
      if(key[0]!=='rate-limit-status'||(key.length!==1&&key.length!==3))return;
      refresh();
    });
  }
  function watch(scope,rpc,id,notify){
    if(!accounts.some(a=>a.account&&a.id===id))return;
    const client=()=>rpc.V(scope,'local');
    listeners.add(notify);
    const stop=observeUsage(scope,()=>loadQuota(client,id));
    loadQuota(client,id);
    return ()=>{listeners.delete(notify);stop()};
  }
  async function readQuota(client,id){
    let timer;
    try{
      const response=await Promise.race([
        client().sendRequest('account/rateLimits/read',{desktopQuotaProfile:id},{timeoutMs:75000}),
        new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('timeout')),75000)})
      ]);
      if(response?.profile!==id||!Array.isArray(response.windows))return {error:'额度响应不匹配'};
      return {windows:response.windows,metered:response.metered};
    }catch(error){
      return {error:/timeout|timed out/i.test(error?.message)?'请求超时':'额度请求失败'};
    }finally{clearTimeout(timer)}
  }
  function loadQuota(client,only){
    for(const {id} of secondary){
      if(only&&only!==id)continue;
      const state=snapshots.get(id);
      if(state?.loading)continue;
      snapshots.set(id,{...state,loading:true});
      readQuota(client,id).then(result=>{
        snapshots.set(id,{...(result.error?state:null),...result,loading:false});
        for(const notify of listeners)notify();
        renderAll();
      });
    }
    renderAll();
  }
  // Use the menu's own RPC scope, even if the transport lives in another process.
  const refs=new WeakMap();
  function quotaRef(scope,rpc){
    if(accounts.length<2)return;
    if(!refs.has(scope)){
      const client=()=>rpc.V(scope,'local');
      refs.set(scope,root=>{
        if(!root)return;
        mounted.set(root,client);
        const stop=observeUsage(scope,()=>loadQuota(client));
        loadQuota(client);
        return ()=>{stop();mounted.delete(root)};
      });
    }
    return refs.get(scope);
  }
  window.__desktopChannels={selectModel,watch,exhausted,multi:accounts.length>1,quotaRef,updateActive,choose,current:()=>pending,
    bind(id){
      if(!pending||id==null)return;
      homeId=id;
      drafts.set(id,pending);
      clear();
    },
    draft(id){return drafts.get(id)},
    home(){return drafts.get(homeId)},
    provider(scope,host,thread,provider){
      if(host!=='local')return false;
      if(thread==null){
        if(scope.placement==='side'||scope.conversationId!=null)return false;
        const choice=drafts.get(scope.clientThreadId)??(scope.kind==='new'&&scope.entrypoint==='home'?this.home():null);
        provider=choice?.id;
      }
      return provider;
    },
    relay(...args){
      const provider=this.provider(...args);
      return !!provider&&provider!=='openai'&&channels.some(c=>c.id===provider);
    },
    reasons(value,relay){
      if(!relay||!value)return value;
      return value.split(',').filter(r=>r!=='usage-limit'&&r!=='reserve-limit').join(',');
    },
    customModel(model,provider){
      return channels.some(c=>c.id===provider&&!c.account&&c.id!=='openai'&&c.model===model);
    },
    select(id){choose(()=>this.bind(id??homeId))},
    apply(id,params,host){
      const choice=drafts.get(id);
      if(!choice)return params;
      if(host!=='local'||params.sideConversation||(params.mode??'default')!=='default')
        throw Error('所选渠道只支持本地新聊天，已停止发送。');
      const mode=params.collaborationMode;
      return {...params,...(choice.id==='openai'?{}:{skipAutoTitleGeneration:true}),config:{...params.config,model_provider:choice.id,model:choice.model},
        ...(mode?{collaborationMode:{...mode,settings:{...mode.settings,model:choice.model}}}:{})};
    },
    finish(id){if(drafts.delete(id))changed()}
  };
})();
