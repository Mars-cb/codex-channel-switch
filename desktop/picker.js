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
  function choose(next){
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
    button('取消',()=>dialog.close());
    const node=dialog;node.onclose=()=>node.remove();
    document.body.append(node);node.showModal();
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
  function renderQuota(root){
    root.replaceChildren();
    root.style.cssText='padding:8px 10px;min-width:222px;max-height:56vh;overflow:auto;font-size:12px;line-height:1.5;font-variant-numeric:tabular-nums';
    const title=textNode(root,'div','剩余额度','display:flex;align-items:center;justify-content:space-between;font-weight:600;margin-bottom:5px');
    const refresh=textNode(title,'button','刷新','cursor:pointer;font-size:12px;font-weight:400');
    refresh.type='button';
    refresh.onclick=e=>{e.stopPropagation();loadQuota(true)};
    if(active&&!accounts.includes(active))
      textNode(root,'div','当前中转 · '+active.name,'padding:6px 0;color:var(--color-text-primary);overflow-wrap:anywhere');
    for(const account of accounts){
      const row=textNode(root,'div','','padding:5px 8px;margin:4px 0;border:1px solid transparent;border-radius:9px');
      if(active===account){
        row.style.background='rgba(16,163,127,.10)';
        row.style.borderColor='rgba(16,163,127,.55)';
        row.setAttribute('aria-current','true');
      }
      textNode(row,'strong',account.name+(active===account?' · 当前':''),'font-size:13px');
      const state=snapshots.get(account.id);
      if(!state?.windows){
        textNode(row,'span',state?.error?'  暂时不可用':'  读取中…','opacity:.7');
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
  function loadQuota(force=false){
    for(const {id} of accounts){
      const state=snapshots.get(id);
      if(state?.loading||(!force&&state&&Date.now()-state.time<60000))continue;
      snapshots.set(id,{loading:true});
      Promise.resolve().then(()=>window.__desktopQuotaRead(id)).then(result=>{
        if(result?.profile!==id||!Array.isArray(result.windows))throw Error('Quota response mismatch');
        snapshots.set(id,{windows:result.windows,metered:result.metered,time:Date.now()});
      }).catch(()=>snapshots.set(id,{error:true,time:Date.now()})).finally(renderAll);
    }
    renderAll();
  }
  function quotaRef(root){
    if(!root||accounts.length<2)return;
    const timer=setInterval(()=>{if(!document.hidden)loadQuota()},60000);
    mounted.set(root,timer);
    loadQuota();
    return ()=>{clearInterval(timer);mounted.delete(root)};
  }
  window.__desktopChannels={quotaRef,updateActive,choose,current:()=>pending,
    bind(id){
      if(!pending||id==null)return;
      homeId=id;
      drafts.set(id,pending);
      clear();
    },
    draft(id){return drafts.get(id)},
    home(){return drafts.get(homeId)},
    relay(scope,host,thread,provider){
      if(host!=='local')return false;
      if(thread==null){
        if(scope.placement==='side'||scope.conversationId!=null)return false;
        const choice=drafts.get(scope.clientThreadId)??(scope.kind==='new'&&scope.entrypoint==='home'?this.home():null);
        provider=choice?.id;
      }
      return !!provider&&provider!=='openai'&&channels.some(c=>c.id===provider);
    },
    reasons(value,relay){
      if(!relay||!value)return value;
      return value.split(',').filter(r=>r!=='usage-limit'&&r!=='reserve-limit').join(',');
    },
    customModel(model){return channels.some(c=>!c.account&&c.id!=="openai"&&c.model===model)},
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
