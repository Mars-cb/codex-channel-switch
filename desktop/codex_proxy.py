#!/usr/bin/env python3.11
"""Launch the desktop server in account mode without changing shared settings."""
import json
import queue
import http.client
import time
from urllib.parse import urlsplit, urlencode
import re
import tomllib
import sqlite3
import subprocess
import threading
import uuid
import os
import sys
from pathlib import Path

CATALOG_READY = object()
DELETE_READY = object()
FALLBACK = None
ORIGINAL = Path('__CODEX_ORIGINAL__')


def desktop_args(args):
    if 'app-server' not in args:
        return args
    home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    try:
        model = json.loads((home / 'channel-switch.json').read_text()).get('openai')
    except (OSError, ValueError, AttributeError):
        model = None
    model = model or FALLBACK
    overrides = ['-c', 'model_provider="openai"']
    if isinstance(model, str) and model.strip():
        overrides += ['-c', 'model=' + json.dumps(model)]
    return [*args, *overrides]



ACCOUNTS = {}
PRIMARY = 'openai'
EXTENSION = Path(__file__).resolve().parents[2]


def relay_args(env, entries=None):
    args=[]
    for path in sorted((EXTENSION/'relays').glob('*.json')):
        entry=json.loads(path.read_text())
        key=entry['id']
        if entries is not None:
            entries[key] = entry
        variable='DESKTOP_CHANNEL_'+key.upper()
        env[variable]=entry['secret']
        fields={'name':entry['name'],'base_url':entry['url'],'wire_api':'responses','env_key':variable}
        for field,value in fields.items():
            args.extend(['-c',f'model_providers.{key}.{field}='+json.dumps(value,ensure_ascii=False)])
    return args



def configured_relay(provider):
    config = tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    item = config.get('model_providers', {}).get(provider, {})
    if not item.get('base_url'):
        return None
    headers = dict(item.get('http_headers', {}))
    for name, key in item.get('env_http_headers', {}).items():
        if os.environ.get(key):
            headers[name] = os.environ[key]
    secret = item.get('experimental_bearer_token')
    if item.get('env_key'):
        secret = os.environ.get(item['env_key'])
        if not secret:
            raise ValueError('中转密钥环境变量未设置。')
    return dict(url=item['base_url'], secret=secret, headers=headers,
                query=item.get('query_params', {}))


def relay_models(entry):
    """Keep unique authenticated model IDs in relay order."""
    url = urlsplit(entry['url'])
    if url.username is not None or url.query or url.fragment or not url.hostname:
        raise ValueError('Invalid relay URL')
    if url.scheme == 'https':
        connection = http.client.HTTPSConnection
    elif url.scheme == 'http' and url.hostname in ('localhost','127.0.0.1','::1'):
        connection = http.client.HTTPConnection
    else:
        raise ValueError('Unsafe relay URL')
    client = connection(url.hostname, url.port, timeout=5)
    try:
        # Do not follow redirects with the service credential.
        headers = dict(entry.get('headers', {}))
        if entry.get('secret') and not any(k.lower() == 'authorization' for k in headers):
            headers['Authorization'] = 'Bearer ' + entry['secret']
        path = url.path.rstrip('/') + '/models'
        if entry.get('query'):
            path += '?' + urlencode(entry['query'])
        client.request('GET', path, headers=headers)
        response = client.getresponse()
        if response.status != 200:
            raise ValueError('Model list unavailable')
        rows = json.loads(response.read(2_000_000))['data']
        return dict.fromkeys(r['id'] for r in rows if isinstance(r.get('id'),str) and r['id'])
    finally:
        client.close()


# The desktop resolver discards saved efforts absent from the model menu.
RELAY_EFFORTS = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra')


def relay_catalog(result, allowed):
    native = {row['model']: row for row in result['data']}
    rows = []
    for model in allowed:
        if model in native:
            row = dict(native[model])
            if row.get('hidden'):
                row['hidden'] = False
        else:
            row = dict(id=model, model=model, displayName=model, description='',
                       hidden=False, isDefault=False, upgrade=None, availabilityNux=None,
                       supportedReasoningEfforts=[
                           dict(reasoningEffort=level, description='')
                           for level in RELAY_EFFORTS
                       ], defaultReasoningEffort='none',
                       inputModalities=['text'], supportsPersonality=False,
                       additionalSpeedTiers=[], serviceTiers=[])
        rows.append(row)
    if rows and not any(row.get('isDefault') for row in rows):
        rows[0]['isDefault'] = True
    # The relay supplies the entire list independently of native pagination.
    return {**result, 'data': rows, 'nextCursor': None}


def pump(stream, events, source):
    try:
        for line in stream:
            events.put((source, json.loads(line)))
    finally:
        events.put((source, None))


def send(stream, message):
    stream.write(json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode()+b'\n')
    stream.flush()


def finish_delete(events, tid, reply):
    events.put((DELETE_READY, reply))
    # Native thread/deleted arrives after the response on the private server.
    # Mirror it on the desktop connection, without forwarding other events.
    if 'result' in reply:
        events.put((DELETE_READY, {'method':'thread/deleted', 'params':{'threadId':tid},
                                   'emittedAtMs':int(time.time()*1000)}))


def delete_local(home, tid, key, events):
    """Use a short-lived native server. Never register it as a chat backend."""
    reply = {'id':key, 'error':{'code':-32001, 'message':'原账户本地会话删除失败，请检查本地会话文件。'}}
    try:
        env = {k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'CODEX_'))}
        env['CODEX_HOME'] = str(home)
        with subprocess.Popen([str(ORIGINAL), 'app-server'], env=env, cwd=home,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            timer = threading.Timer(20, child.kill)
            timer.start()
            try:
                send(child.stdin, {'id':1, 'method':'initialize', 'params':{
                    'clientInfo':{'name':'local_delete','version':'1'},
                    'capabilities':{'experimentalApi':True}}})
                ready = False
                for line in child.stdout:
                    obj = json.loads(line)
                    if 'method' in obj:
                        continue
                    if not ready and obj.get('id') == 1:
                        if obj.get('result', {}).get('codexHome') != str(home):
                            break
                        ready = True
                        send(child.stdin, {'method':'initialized'})
                        send(child.stdin, {'id':2, 'method':'thread/delete', 'params':{'threadId':tid}})
                    elif ready and obj.get('id') == 2:
                        if 'result' in obj:
                            reply = {'id':key, 'result':obj['result']}
                        break
            finally:
                child.stdin.close()
                child.wait()
                timer.cancel()
    except (OSError, ValueError, AttributeError):
        pass
    finally:
        finish_delete(events, tid, reply)


class Router:
    """Keep login state in the original servers. Store channel bindings and reasoning preferences."""

    def __init__(self, args, db):
        self.args = args
        self.db = db
        db.execute('CREATE TABLE IF NOT EXISTS routes(thread TEXT PRIMARY KEY, profile TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS channel_bindings(thread TEXT PRIMARY KEY, provider TEXT NOT NULL, model TEXT)')
        db.execute('CREATE TABLE IF NOT EXISTS channel_efforts(thread TEXT PRIMARY KEY, model TEXT, effort TEXT NOT NULL)')
        self.effort_updates = {}
        self.catalogs = {}
        self.catalog_wait = {}
        self.catalog_requests = {}
        self.relays = {}
        self.starts = {}
        self.model_updates = {}
        self.routes = dict(db.execute('SELECT thread,profile FROM routes'))
        self.events = queue.Queue(maxsize=512)
        self.children = {}
        self.pending = {}
        self.quota_reads = {}
        self.approvals = {}
        self.init = None
        self.waiting = {}

    def check_relay(self, provider, msg, model=None):
        if not isinstance(provider,str) or provider == PRIMARY or provider in ACCOUNTS:
            return True
        if provider.startswith('desktop_relay_'):
            if not self.available(provider):
                raise ValueError('中转已不可用。')
            entry = json.loads((EXTENSION/'relays'/(provider+'.json')).read_text())
            if entry != self.relays.get(provider):
                raise ValueError('中转配置已变更，请重启客户端。')
        else:
            # Keep existing TOML sessions usable even during a catalog outage.
            if msg['method'] != 'model/list':
                return True
            entry = configured_relay(provider)
            if entry is None:
                return True
        expires,allowed = self.catalogs.get(provider,(0,None))
        if time.monotonic() >= expires:
            waiting = self.catalog_wait.setdefault(provider,[])
            waiting.append(msg)
            if len(waiting)==1:
                def fetch():
                    try:
                        ids = relay_models(entry)
                    except (OSError,ValueError,KeyError,TypeError,AttributeError,http.client.HTTPException):
                        ids = None
                    self.events.put((CATALOG_READY,(provider,ids)))
                threading.Thread(target=fetch,daemon=True).start()
            return False
        if not allowed:
            raise ValueError('无法核实中转模型列表，请检查服务地址、密钥和 /models 接口后重试。')
        if model and model not in allowed:
            raise ValueError('此中转未列出所选模型，请在官方模型菜单中重新选择。')
        if msg['method']=='model/list':
            self.catalog_requests[msg['id']] = allowed
        return True

    def catalog_ready(self, provider, ids):
        self.catalogs[provider] = (time.monotonic()+(30 if ids else 3),ids)
        for msg in self.catalog_wait.pop(provider):
            self.request(msg)

    def binding(self, tid):
        if not tid:
            return None
        return self.db.execute('SELECT provider,model FROM channel_bindings WHERE thread=?',
                               (tid,)).fetchone()

    def remember(self, tid, provider, model):
        if not tid or not provider:
            return
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO channel_bindings VALUES (?,?,?)',
                            (tid,provider,model))
            if model:
                self.db.execute('UPDATE channel_bindings SET model=? WHERE thread=? AND provider=? AND model IS NULL',
                                (model,tid,provider))

    def saved_effort(self, tid, owner, model):
        saved = self.db.execute('SELECT effort FROM channel_efforts WHERE thread=? AND model IS ?',
                                (tid,model)).fetchone()
        if saved:
            return saved[0]
        # Bootstrap existing chats before resume can replace their indexed effort.
        folder = '.codex' if owner == PRIMARY else '.codex-account'+owner.removeprefix('desktop_account_')
        path = Path.home()/folder/'state_5.sqlite'
        if not path.is_file():
            return None
        db = sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)
        try:
            if 'reasoning_effort' not in {r[1] for r in db.execute('PRAGMA table_info(threads)')}:
                return None
            row = db.execute('SELECT reasoning_effort FROM threads WHERE id=? AND model=?',
                             (tid,model)).fetchone()
            return row[0] if row and row[0] in RELAY_EFFORTS else None
        finally:
            db.close()

    def previous(self, tid, owner):
        # Older conversations predate channel_bindings. Read only their native metadata.
        if owner != PRIMARY and owner not in ACCOUNTS:
            return None
        folder = '.codex' if owner == PRIMARY else '.codex-account'+owner.removeprefix('desktop_account_')
        path = Path.home()/folder/'state_5.sqlite'
        if not path.is_file():
            return None
        db = sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=1)
        try:
            row = db.execute('SELECT model_provider,model FROM threads WHERE id=?',(tid,)).fetchone()
        finally:
            db.close()
        if row:
            self.remember(tid,owner if owner != PRIMARY else row[0],row[1])
        return self.binding(tid)

    def available(self, provider):
        if provider == PRIMARY or provider in ACCOUNTS:
            folder = '.codex' if provider == PRIMARY else '.codex-account'+provider.removeprefix('desktop_account_')
            return (Path.home()/folder/'auth.json').is_file()
        if provider.startswith('desktop_relay_'):
            if not re.fullmatch('desktop_relay_[0-9a-f]{16}',provider):
                return False
            path = EXTENSION/'relays'/(provider+'.json')
            return path.is_file() and json.loads(path.read_text()).get('id') == provider
        config = tomllib.loads((Path.home()/'.codex/config.toml').read_text())
        return provider in config.get('model_providers',{})

    def scoped_params(self, method, tid, owner, p, binding):
        provider,model = binding
        expected = provider if provider.startswith('desktop_account_') else PRIMARY
        if owner != expected or not self.available(provider):
            raise ValueError('会话原账户或中转不可用，已停止发送。')
        native = PRIMARY if owner != PRIMARY else provider
        cfg = p.get('config') or {}
        if any(v and v not in (provider,native) for v in (p.get('modelProvider'),cfg.get('model_provider'))):
            raise ValueError('会话渠道不一致，已停止发送。')
        if method == 'thread/resume':
            p = {**p,'modelProvider':native}
            if model:
                p['model'] = model
            effort = self.saved_effort(tid, owner, model)
            if effort:
                cfg = {**cfg, 'model_reasoning_effort':effort}
            if cfg:
                p['config'] = {**cfg,'model_provider':native,**({'model':model} if model else {})}
        if method == 'turn/start':
            if not model or any(t==tid for t,_ in self.model_updates.values()):
                raise ValueError('会话模型尚未确认，请先在官方菜单选择模型。')
            mode = p.get('collaborationMode') or {}
            settings = mode.get('settings') or {}
            if any(v and v!=model for v in (p.get('model'),settings.get('model'),cfg.get('model'))):
                raise ValueError('请求模型与会话绑定不一致，已停止发送。请在本会话重新选择模型。')
            p = {**p,'model':model}
            if mode:
                p['collaborationMode'] = {**mode,'settings':{**settings,'model':model}}
        return p

    def start(self, profile):
        env = os.environ.copy()
        args = desktop_args(self.args)
        if profile == PRIMARY:
            args += relay_args(env,self.relays)
        if profile != PRIMARY:
            home = Path.home()/('.codex-account'+profile.removeprefix('desktop_account_'))
            if profile not in ACCOUNTS or not (home/'auth.json').is_file():
                raise FileNotFoundError('Account unavailable')
            env['CODEX_HOME'] = str(home)
            for key in ('OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL','CODEX_SESSION_ID','CODEX_THREAD_ID'):
                env.pop(key, None)
            args = [*self.args,'-c','model_provider="openai"','--forced-login-method','chatgpt']
            if ACCOUNTS[profile]:
                args += ['-c','model='+json.dumps(ACCOUNTS[profile])]
        child = subprocess.Popen([str(ORIGINAL),*args],env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.children[profile] = child
        threading.Thread(target=pump,args=(child.stdout,self.events,profile),daemon=True).start()
        if profile != PRIMARY:
            self.waiting[profile] = []
            send(child.stdin,self.init)

    def bind(self, profile, thread):
        if not thread or profile == PRIMARY:
            return
        if thread not in self.routes:
            with self.db:
                self.db.execute('INSERT OR IGNORE INTO routes VALUES (?,?)',(thread,profile))
                if self.db.execute('SELECT profile FROM routes WHERE thread=?',(thread,)).fetchone()[0] != profile:
                    raise RuntimeError('Conflicting thread owner')
            self.routes[thread] = profile
        if self.routes[thread] != profile:
            raise RuntimeError('Conflicting thread owner')

    def emit(self, obj):
        send(sys.stdout.buffer,obj)

    def write(self, profile, obj):
        if profile not in self.children:
            self.start(profile)
        if profile in self.waiting:
            self.waiting[profile].append(obj)
        else:
            send(self.children[profile].stdin,obj)

    def relay_setup(self, params):
        import base64
        import tempfile
        if params['desktopSetup']=='relayInfo':
            import runpy
            return runpy.run_path(str(EXTENSION/'manage.py'))['relay_info'](params['id'])
        if params['desktopSetup']=='deleteRelay':
            import runpy
            remove=runpy.run_path(str(EXTENSION/'manage.py'))['delete_relay']
            remove(params['id'],params.get('confirmDefault') is True)
            return {'deleted':True}
        if params['desktopSetup']=='relayKey':
            if not getattr(self,'relay_key',None):
                self.relay_key=tempfile.TemporaryDirectory()
            private=Path(self.relay_key.name)/'key.pem'
            if not private.exists():
                subprocess.run(['openssl','genpkey','-algorithm','RSA','-pkeyopt','rsa_keygen_bits:3072',
                                '-out',str(private)],check=True,stderr=subprocess.DEVNULL,timeout=10)
            public=subprocess.check_output(['openssl','pkey','-in',str(private),'-pubout','-outform','DER'])
            return {'key':base64.b64encode(public).decode()}
        secret = ''
        if params.get('sealed'):
            private=Path(self.relay_key.name)/'key.pem'
            secret=subprocess.check_output(['openssl','pkeyutl','-decrypt','-inkey',str(private),
                    '-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256',
                    '-pkeyopt','rsa_mgf1_md:sha256'],input=base64.b64decode(params['sealed'],validate=True),
                    stderr=subprocess.DEVNULL,timeout=5).decode('ascii')
        import runpy
        add=runpy.run_path(str(EXTENSION/'manage.py'))['add_relay']
        try:
            add(params['name'],params['url'],secret,params.get('id'))
        except ValueError as error:
            return {'saved':False,'message':str(error)}
        return {'saved':True}

    def offline_delete(self, owner, tid, key):
        # A stale or conflicting route must never fall through to the primary home.
        match = re.fullmatch(r'desktop_account_([0-9]+)', owner)
        route = self.db.execute('SELECT profile FROM routes WHERE thread=?', (tid,)).fetchone()
        binding = self.binding(tid)
        if (not match or route != (owner,) or (binding and binding[0] != owner)
                or not isinstance(tid, str) or str(uuid.UUID(tid)) != tid):
            raise ValueError('无法核对本地会话归属，已停止删除。')
        home = Path.home()/('.codex-account'+match[1])
        state = home/'state_5.sqlite'
        if home.is_symlink() or state.is_symlink():
            raise ValueError('账户目录异常，已停止删除。')
        db = sqlite3.connect(state.as_uri()+'?mode=ro', uri=True, timeout=1)
        try:
            row = db.execute('SELECT rollout_path FROM threads WHERE id=?', (tid,)).fetchone()
        finally:
            db.close()
        if row is None and binding:
            # Retry after a successful delete whose notification was lost.
            for folder in ('sessions', 'archived_sessions'):
                root = home/folder
                if root.is_symlink():
                    raise ValueError('账户目录异常，已停止删除。')
                if not root.exists():
                    continue
                def fail_scan(error):
                    raise error
                for _, _, files in os.walk(root, onerror=fail_scan):
                    if any(name.endswith('-'+tid+'.jsonl') for name in files):
                        raise ValueError('本地会话索引缺失，已停止删除。')
            finish_delete(self.events, tid, {'id':key, 'result':{}})
            return
        path = Path(row[0]) if row and row[0] else None
        if (not path or not path.is_file() or path.resolve() != path
                or not path.name.endswith('-'+tid+'.jsonl')
                or not any(path.is_relative_to(home/d) for d in ('sessions','archived_sessions'))):
            raise ValueError('未找到原账户的本地会话，已停止删除。')
        threading.Thread(target=delete_local, args=(home, tid, key, self.events), daemon=True).start()

    def request(self, msg):
        method = msg.get('method')
        key = msg.get('id')
        if not method:
            owner, original = self.approvals.pop(key,(PRIMARY,key))
            self.write(owner,{**msg,'id':original})
            return
        if method == 'initialize':
            self.init = msg
        p = msg.get('params') or {}
        if method=='account/rateLimits/read' and p.get('desktopSetup') in ('relayKey','saveRelay','deleteRelay','relayInfo'):
            try:
                result=self.relay_setup(p)
            except Exception:
                result={'saved':False,'message':'无法更新服务，请检查本机配置。'}
            self.emit({'id':key,'result':result})
            return
        if method=='account/rateLimits/read' and p.get('desktopSetup')=='account':
            try:
                subprocess.Popen([sys.executable,str(EXTENSION/'manage.py'),p['desktopSetup']],
                                 stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,start_new_session=True)
                self.emit({'id':key,'result':{'opened':True}})
            except OSError:
                self.emit({'id':key,'error':{'code':-32001,'message':'无法打开设置'}})
            return
        cfg = p.get('config') or {}
        # The MCP panel creates empty conversations in a separate proxy process.
        tid = p.get('threadId') or p.get('conversationId')
        original_msg = msg
        if method == 'model/list' and 'desktopThread' in p:
            p = dict(p)
            tid = p.pop('desktopThread')
            msg = {**msg, 'params':p}
        if method == 'thread/list' and not p.get('cursor'):
            self.routes.update(self.db.execute('SELECT thread,profile FROM routes'))
        elif tid and tid not in self.routes:
            self.routes.update(self.db.execute('SELECT thread,profile FROM routes WHERE thread=?',(tid,)))
        owner = self.routes.get(tid,PRIMARY)
        if method == 'account/rateLimits/read' and 'desktopQuotaProfile' in p:
            owner = p['desktopQuotaProfile']
            if owner != PRIMARY and owner not in ACCOUNTS:
                self.emit({'id':key,'error':{'code':-32602,'message':'Unknown quota profile'}})
                return
            self.quota_reads[key] = owner
            p = {'excludeResetCreditDetails': True}
            msg = {**msg,'params':p}
        choice = cfg.get('model_provider') or p.get('modelProvider')
        # Both requests can precede a thread ID. Only the desktop knows profile aliases.
        if method in ('thread/start', 'model/list'):
            if method == 'model/list' and tid in self.routes:
                owner = self.routes[tid]
            elif choice in ACCOUNTS:
                owner = choice
            elif isinstance(choice,str) and choice.startswith('desktop_account_'):
                self.emit({'id':key,'error':{'code':-32001,'message':'所选账户未配置，已停止发送。'}})
                return
        try:
            if method == 'thread/delete':
                binding = self.binding(tid)
                if (binding and binding[0].startswith('desktop_account_')
                        and binding[0] != owner):
                    raise ValueError('会话账户路由不一致，已停止删除。')
                if owner != PRIMARY and (owner not in ACCOUNTS or not self.available(owner)):
                    if key is None or p.get('threadId') != tid:
                        raise ValueError('缺少删除请求标识。')
                    self.offline_delete(owner, tid, key)
                    return
            if method == 'thread/start':
                provider = choice or PRIMARY
                if not self.available(provider):
                    raise ValueError('所选渠道不可用，已停止新建会话。')
                model = cfg.get('model') or p.get('model')
                if not self.check_relay(provider,original_msg,model):
                    return
                if not model and provider in self.relays:
                    preferred = self.relays[provider].get('model')
                    if preferred in self.catalogs[provider][1]:
                        model = preferred
                self.starts[key] = (provider,model)
                p = {**p,'modelProvider':provider}
                if model:
                    p['model'] = model
                msg = {**msg,'params':p}
            elif tid and method in ('thread/resume','thread/settings/update','turn/start','turn/steer','model/list'):
                binding = self.binding(tid) or self.previous(tid,owner)
                if binding and method == 'model/list':
                    owner = self.routes.get(tid,PRIMARY)
                    expected = binding[0] if binding[0].startswith('desktop_account_') else PRIMARY
                    if owner != expected or not self.available(binding[0]):
                        raise ValueError('无法加载原渠道的模型列表。')
                    p = {**p,'modelProvider':binding[0]}
                elif binding:
                    p = self.scoped_params(method,tid,owner,p,binding)
                elif method in ('turn/start','turn/steer'):
                    raise ValueError('无法确认会话渠道，请重新打开会话。')
                if binding and method in ('turn/start','turn/steer','thread/settings/update'):
                    model = p.get('model') if method=='thread/settings/update' else binding[1]
                    if model and not self.check_relay(binding[0],original_msg,model):
                        return
                if method == 'thread/settings/update' and p.get('model'):
                    if any(t==tid for t,_ in self.model_updates.values()):
                        raise ValueError('正在切换本会话的模型，请稍后再试。')
                    self.model_updates[key] = (tid,p['model'])
                msg = {**msg,'params':p}
            if method=='model/list' and not self.check_relay(p.get('modelProvider'),original_msg):
                return
        except (ValueError,OSError,sqlite3.Error) as error:
            message = str(error) if type(error) is ValueError else '无法核对会话配置，已停止发送。'
            self.emit({'id':key,'error':{'code':-32001,'message':message}})
            return
        if owner != PRIMARY:
            p = dict(p)
            if 'modelProvider' in p:
                p['modelProvider'] = PRIMARY
            if cfg:
                p['config'] = {**p['config'],'model_provider':PRIMARY}
            msg = {**msg,'params':p}
        targets = {owner:msg}
        if method == 'thread/list' and not p.get('cursor'):
            for profile in set(self.routes.values()) & ACCOUNTS.keys():
                ids = [k for k,v in self.routes.items() if v==profile]
                if p.get('includedThreadIds') is not None:
                    ids = [k for k in ids if k in p['includedThreadIds']]
                if ids:
                    targets[profile] = {**msg,'params':{**p,'includedThreadIds':ids[-100:]}}
        if 'id' in msg:
            if method in ('thread/settings/update','turn/start','thread/resume') and tid:
                settings = (p.get('collaborationMode') or {}).get('settings') or {}
                effort = (settings.get('reasoning_effort') or p.get('effort') or
                          p.get('reasoningEffort') or (p.get('config') or {}).get('model_reasoning_effort'))
                if effort in RELAY_EFFORTS:
                    self.effort_updates[key] = (tid,effort)
            self.pending[key] = (method,set(targets),{})
        for profile,request in targets.items():
            try:
                self.write(profile,request)
            except (OSError,ValueError):
                self.failure(profile,key)

    def failure(self,profile,key):
        if key in self.pending:
            self.reply(profile,{'id':key,'error':{'code':-32001,'message':'所选账户后端不可用，请检查登录状态。'}})

    def reply(self,profile,msg):
        key = msg['id']
        if key not in self.pending:
            return
        method,remaining,parts = self.pending[key]
        if profile not in remaining:
            return
        remaining.remove(profile)
        parts[profile] = msg
        result = msg.get('result')
        if isinstance(result,dict) and profile != PRIMARY:
            thread = result.get('thread')
            if isinstance(thread,dict):
                self.bind(profile,thread.get('id'))
                thread['modelProvider'] = profile
        if remaining:
            return
        del self.pending[key]
        allowed = self.catalog_requests.pop(key,None)
        if allowed is not None and isinstance(result,dict):
            msg = {**msg,'result':relay_catalog(result,allowed)}
        start = self.starts.pop(key,None)
        update = self.model_updates.pop(key,None)
        if 'result' in msg and update:
            tid, model = update
            with self.db:
                self.db.execute('UPDATE channel_bindings SET model=? WHERE thread=?',(model,tid))
        if isinstance(result,dict) and method in ('thread/start','thread/resume','thread/fork'):
            thread = result.get('thread') or {}
            tid = thread.get('id')
            provider = thread.get('modelProvider') or result.get('modelProvider')
            model = result.get('model') or thread.get('model')
            if start:
                provider = provider or start[0]
                model = start[1] or model
            known = self.binding(tid)
            if (start and provider != start[0]) or (known and known[0]!=provider):
                self.emit({'id':key,'error':{'code':-32001,'message':'返回渠道与会话绑定不符。'}})
                return
            self.remember(tid,provider,model)
        preference = self.effort_updates.pop(key,None)
        if 'result' in msg and preference:
            thread_id, effort = preference
            binding = self.binding(thread_id)
            if binding:
                with self.db:
                    self.db.execute('INSERT OR REPLACE INTO channel_efforts VALUES (?,?,?)',
                                    (thread_id,binding[1],effort))
        if key in self.quota_reads:
            owner = self.quota_reads.pop(key)
            if isinstance(result,dict):
                snapshot = (result.get('rateLimitsByLimitId') or {}).get('codex') or result.get('rateLimits') or {}
                windows = [snapshot.get(name) for name in ('primary','secondary')]
                msg = {'id':key,'result':{'profile':owner,
                    'metered':snapshot.get('planType')=='self_serve_business_usage_based',
                    'windows':[
                    {k:w.get(k) for k in ('usedPercent','windowDurationMins','resetsAt')}
                    for w in windows if isinstance(w,dict)]}}
        if method == 'thread/list' and 'result' not in parts[PRIMARY]:
            self.emit(parts[PRIMARY])
            return
        if method == 'thread/list' and 'result' in parts[PRIMARY]:
            msg = parts[PRIMARY]
            base = msg['result']
            for source,part in parts.items():
                if source == PRIMARY or 'result' not in part:
                    continue
                for t in part['result']['data']:
                    if self.routes.get(t['id']) == source:
                        base['data'].append({**t,'modelProvider':source})
            if len(parts)>1:
                base['data'].sort(key=lambda t:t.get('updatedAt',0),reverse=True)
        self.emit(msg)

    def receive(self, profile, msg):
        if profile in self.waiting and 'method' not in msg and msg.get('id') == self.init['id']:
            queued = self.waiting.pop(profile)
            if 'error' in msg:
                self.children[profile].stdin.close()
                for obj in queued:
                    self.failure(profile,obj.get('id'))
                return
            self.write(profile,{'method':'initialized','params':{}})
            for obj in queued:
                self.write(profile,obj)
            return
        if 'method' not in msg:
            self.reply(profile,msg)
            return
        if profile != PRIMARY:
            p = msg.get('params') or {}
            if not isinstance(p,dict):
                p = {}
            if msg['method']=='thread/started':
                t = p['thread']
                self.bind(profile,t['id'])
                t['modelProvider'] = profile
            if 'id' in msg:
                key = 'profile-'+uuid.uuid4().hex
                self.approvals[key] = (profile,msg['id'])
                msg['id'] = key
            elif not (p.get('threadId') or p.get('conversationId') or p.get('thread') or msg['method'].startswith('thread/')):
                return
        self.emit(msg)

    def run(self):
        self.start(PRIMARY)
        threading.Thread(target=pump,args=(os.fdopen(os.dup(0),"rb"),self.events,None),daemon=True).start()
        try:
            while True:
                profile,msg = self.events.get()
                if profile is DELETE_READY:
                    self.emit(msg)
                elif profile is CATALOG_READY:
                    self.catalog_ready(*msg)
                elif msg is None:
                    if profile in (None,PRIMARY):
                        return
                    self.children.pop(profile,None)
                    self.waiting.pop(profile,None)
                    for key,(_,targets,_) in list(self.pending.items()):
                        if profile in targets:
                            self.failure(profile,key)
                elif profile is None:
                    self.request(msg)
                else:
                    self.receive(profile,msg)
        finally:
            for child in self.children.values():
                try:
                    child.stdin.close()
                except OSError:
                    pass


if __name__ == '__main__':
    args = sys.argv[1:]
    if 'app-server' not in args or any(x in args for x in ('--listen','daemon','proxy','generate-ts','generate-json-schema')):
        os.execv(str(ORIGINAL), [str(ORIGINAL), *desktop_args(args)])
    db = sqlite3.connect(Path(__file__).resolve().parents[1]/'channel-routes.sqlite')
    Router(args,db).run()
