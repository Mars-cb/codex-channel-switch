;(()=>{
  const channels=__CHANNELS__;
  const defaultProviderId=__DEFAULT_CHANNEL__;
  let selectedProviderId=defaultProviderId;
  let pending=null, dialog=null;
  function changed(){window.dispatchEvent(new Event("desktop-channel-change"))}
  function clear(){
    const notify=!!pending;
    pending=null;
    selectedProviderId=defaultProviderId;
    document.getElementById('desktop-channel-badge')?.remove();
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
      selectedProviderId=ch.id;
      try{next()}catch(error){clear();throw error}
      if(!pending)return;
      changed();
      const badge=document.createElement('button');
      badge.id='desktop-channel-badge';
      badge.textContent='本次新聊天 · '+ch.name+' · '+ch.model+'  ×';
      badge.title='取消选择，恢复默认渠道';
      badge.style.cssText='position:fixed;top:46px;right:20px;z-index:2147483600;background:Canvas;color:CanvasText;border:1px solid #8885;border-radius:16px;padding:5px 12px;box-shadow:0 2px 10px #0001;cursor:pointer;max-width:45vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;-webkit-app-region:no-drag';
      badge.onclick=clear;document.body.append(badge);
    });
    button('取消',()=>dialog.close());
    const node=dialog;node.onclose=()=>node.remove();
    document.body.append(node);node.showModal();
  }
  window.addEventListener('popstate',clear);
  for(const name of ['pushState','replaceState']){
    const orig=history[name];
    history[name]=function(...args){
      const result=orig.apply(this,args);
      if(pending && /\/(?:local|threads?|c|conversation)\//.test(location.pathname))clear();
      return result;
    };
  }
  window.__desktopChannels={choose,current:()=>pending,take(){
    const channel=pending;clear();return channel;
  },selectedProvider(){
    return selectedProviderId;
  },modelFor(id){
    return channels.find(ch=>ch.id===id);
  },defaultProviderId};
})();
