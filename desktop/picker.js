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
    for(const ch of channels)button(ch.name+'  ·  '+ch.model+'  ·  '+ch.id,()=>{
      dialog.close();clear();
      pending=ch;
      try{next()}catch(error){clear();throw error}
      clear();
    });
    button('取消',()=>dialog.close());
    const node=dialog;node.onclose=()=>node.remove();
    document.body.append(node);node.showModal();
  }
  window.__desktopChannels={choose,current:()=>pending,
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
    customModel(model){return channels.some(c=>c.id!=="openai"&&c.model===model)},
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
