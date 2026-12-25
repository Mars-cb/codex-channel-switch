#!/usr/bin/env python3.11
import json, os, re, sys, tempfile, tomllib
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).parent
CONFIG=Path(os.environ.get('CODEX_HOME') or (Path.home()/'.codex')).expanduser()/'config.toml'
MODELS=CONFIG.parent/'channel-switch.json'

MIME='text/html;profile=mcp-app'

from desktop_channel import is_desktop, open_chat, desktop_listing, setup
DESKTOP = is_desktop()
URI='ui://channel-switch/desktop-v3.html' if DESKTOP else 'ui://channel-switch/panel.html'

def load():
 text=CONFIG.read_text(encoding='utf-8'); return text,tomllib.loads(text)

def save(text):
 tomllib.loads(text)
 fd,path=tempfile.mkstemp(prefix='.channel-plugin-',dir=str(CONFIG.parent))
 try:
  os.fchmod(fd,0o600)
  with os.fdopen(fd,'w',encoding='utf-8') as f: f.write(text); f.flush(); os.fsync(f.fileno())
  os.replace(path,CONFIG)
 finally:
  if os.path.exists(path):os.unlink(path)

def models():
 try:
  data=json.loads(MODELS.read_text(encoding='utf-8'))
  return data if isinstance(data,dict) and all(isinstance(k,str) and isinstance(v,str) for k,v in data.items()) else {}
 except (OSError,ValueError):return {}

def save_model(key,model):
 data=models()
 if data.get(key)==model:return
 data[key]=model
 fd,path=tempfile.mkstemp(prefix='.channel-models-',dir=str(MODELS.parent))
 try:
  os.fchmod(fd,0o600)
  with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
  os.replace(path,MODELS)
 finally:
  if os.path.exists(path):os.unlink(path)

def listing():
 if DESKTOP:return desktop_listing()
 _,cfg=load(); active=cfg.get('model_provider','openai'); current=cfg.get('model','')
 saved=models(); entries=[{'id':'openai','name':'已登录账户','model':saved.get('openai') or (current if active=='openai' else '')}]
 for key,val in cfg.get('model_providers',{}).items():
  entries.append({'id':key,'name':val.get('name',key),'model':saved.get(key) or (current if active==key else ''),'base_url':val.get('base_url','')})
 return {'providers':entries,'active':active,'model':current}

def choose(args):
 key=args.get('provider',''); model=args.get('model','').strip()
 if not isinstance(key,str) or not isinstance(model,str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,120}',model):raise ValueError('请输入有效模型名。')
 text,cfg=load()
 if key!='openai' and key not in cfg.get('model_providers',{}):raise ValueError('服务商不存在。')
 m=re.search(r'(?m)^\s*\[',text); i=m.start() if m else len(text); head,tail=text[:i],text[i:]
 for k,v in [('model',model),('model_provider',key)]:
  pat=r'(?m)^'+k+r'[ \t]*=[^\n]*$'; line=k+' = '+json.dumps(v,ensure_ascii=False)
  head=re.sub(pat,lambda _:line,head,count=1) if re.search(pat,head) else line+'\n'+head
 old_cfg=load()[1]
 if old_cfg.get('model_provider','openai')=='openai':save_model('openai',old_cfg.get('model',''))
 save_model(key,model); save(head+tail); return {'message':'渠道配置已保存。请在任务完成后手动重启客户端；登录凭据未修改。'}

def add(args):
 key=args.get('id','').strip(); name=args.get('name','').strip(); url=args.get('base_url','').strip(); env=args.get('env_key','').strip(); model=args.get('model','').strip()
 if not re.fullmatch(r'[a-z][a-z0-9_-]{0,47}',key) or key in ('openai','ollama','lmstudio','amazon-bedrock','amazon-bedrock-runtime','gcp'):raise ValueError('服务标识须以小写字母开头，只含小写字母、数字、- 或 _，且不能使用内置标识。')
 u=urlsplit(url)
 if u.scheme!='https' and not (u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):raise ValueError('服务地址须使用 HTTPS，本机地址可使用 HTTP。')
 if not u.hostname or u.username or u.password or u.query or u.fragment:raise ValueError('服务地址无效；不要包含账号密码、查询参数或片段。')
 if not name or len(name)>80 or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,79}',env):raise ValueError('请填写名称和有效的环境变量名。')
 if not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,120}',model):raise ValueError('请输入有效模型名。')
 text,cfg=load()
 if key in cfg.get('model_providers',{}):raise ValueError('服务标识已存在。')
 block='\n[model_providers.'+key+']\n'+''.join(k+' = '+json.dumps(v,ensure_ascii=False)+'\n' for k,v in [('name',name),('base_url',url),('env_key',env),('wire_api','responses')])
 save_model(key,model); save(text.rstrip()+'\n'+block)
 return {'message':'服务已添加。请确保启动 Codex 的环境中存在该密钥环境变量，再选择服务并保存；支持 Responses API 才能使用。','provider':key,'model':model}

def tool(name,args):
 try:
  if name=='channel_open_panel': data=listing()
  elif name=='channel_list':data=listing()
  elif DESKTOP and name=='channel_new_chat':
   data=open_chat(args,listing()['providers'])
  elif DESKTOP and name=='channel_setup':data=setup(args)
  elif DESKTOP:raise ValueError('请使用桌面渠道面板。')
  elif name=='channel_select':data=choose(args)
  elif name=='channel_add':data=add(args)
  else:raise ValueError('未知操作')
  return {'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'structuredContent':data,'isError':False}
 except Exception as e:
  data={'error':str(e) if isinstance(e,(ValueError,FileNotFoundError)) else '操作失败，请检查配置文件。'}
  return {'content':[{'type':'text','text':json.dumps(data,ensure_ascii=False)}],'structuredContent':data,'isError':True}

def definition(name,desc,props,required=(),ui=False,read=False):
 d={'name':name,'description':desc,'inputSchema':{'type':'object','properties':props,'required':list(required),'additionalProperties':False},'annotations':{'readOnlyHint':read,'destructiveHint':False,'openWorldHint':False}}
 d['_meta']={'ui':{'resourceUri':URI,'visibility':['model','app']},'openai/ui':{'entrypoints':[{'type':'thread'},{'type':'global'}]},'openai/outputTemplate':URI,'openai/widgetAccessible':True} if ui else {'ui':{'visibility':['model','app']}}
 if ui: d['title']='Codex 渠道切换'
 return d
S={'type':'string'}
def original_tools():
 return [definition('channel_open_panel','打开 Codex 渠道切换和新增服务面板。',{},ui=True,read=True),definition('channel_list','读取渠道列表，不读取密钥。',{},read=True),definition('channel_select','仅在用户明确指定目标渠道和模型时切换配置。',{'provider':S,'model':S},('provider','model')),definition('channel_add','仅在用户明确要求时添加兼容 Responses API 的渠道；只填写环境变量名，不要输入或输出密钥。',{'id':S,'name':S,'base_url':S,'env_key':S,'model':S},('id','name','base_url','env_key','model'))]

def tools():
 result=original_tools()
 if DESKTOP:
  new=definition('channel_new_chat','从桌面面板按渠道新建空会话。',{'provider':S,'cwd':S},('provider',))
  new['_meta']['ui']['visibility']=['app']
  manage=definition('channel_setup','管理本机中转和登录账户。',{**{k:S for k in ('action','id','name','url','sealed')},'confirmDefault':{'type':'boolean'}},('action',))
  manage['_meta']['ui']['visibility']=['app']
  manage['annotations']['destructiveHint']=True
  result=result[:2]+[new,manage]
 return result

def main():
 for line in sys.stdin:
  try:
   msg=json.loads(line)
   if 'id' not in msg:continue
   method=msg.get('method'); p=msg.get('params') or {}
   if method=='initialize': result={'protocolVersion':p.get('protocolVersion','2025-06-18'),'capabilities':{'tools':{},'resources':{}},'serverInfo':{'name':'channel-switch','version':'1.0.0'}}
   elif method=='ping':result={}
   elif method=='tools/list':result={'tools':tools()}
   elif method=='tools/call':result=tool(p.get('name'),p.get('arguments') or {})
   elif method=='resources/list':result={'resources':[{'uri':URI,'name':'渠道切换','mimeType':MIME}]}
   elif method=='resources/read' and p.get('uri')==URI:result={'contents':[{'uri':URI,'mimeType':MIME,'text':(ROOT/('desktop.html' if DESKTOP else 'panel.html')).read_text(encoding='utf-8'),'_meta':{'ui':{'prefersBorder':True,'csp':{'connectDomains':[],'resourceDomains':[]}}}}]}
   else:
    print(json.dumps({'jsonrpc':'2.0','id':msg['id'],'error':{'code':-32601,'message':'Method not found'}}),flush=True); continue
   print(json.dumps({'jsonrpc':'2.0','id':msg['id'],'result':result},ensure_ascii=False),flush=True)
  except Exception:
   print('channel-switch request failed',file=sys.stderr,flush=True)
if __name__=='__main__':main()
