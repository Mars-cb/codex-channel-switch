"""Local desktop-only channel setup. No secrets pass through renderer RPC."""
import http.client
import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
STORE = ROOT / 'relays'
APP = Path.home()/'.local/opt/chatgpt/usr/lib/chatgpt/resources/codex'


def relays():
    for path in sorted(STORE.glob('*.json')):
        yield json.loads(path.read_text())


def relay_address(url, secret):
    address = urlsplit(url)
    local = address.hostname in ('localhost','127.0.0.1','::1')
    if (not address.hostname or address.username is not None or address.query or address.fragment
            or address.scheme != 'https' and not (local and address.scheme == 'http')
            or re.search(r'[\s\\]',url)):
        raise ValueError('请输入 HTTPS 地址，本机允许 HTTP。请去掉账号、查询参数和片段。')
    try:
        address.port
    except ValueError:
        raise ValueError('端口号无效。') from None
    if not secret or not secret.isascii() or not secret.isprintable():
        raise ValueError('请填写有效 API Key。')
    return address


def relay_models(url, secret):
    address = relay_address(url, secret)
    transport = http.client.HTTPSConnection if address.scheme == 'https' else http.client.HTTPConnection
    conn = transport(address.hostname, address.port, timeout=6)
    try:
        # Never forward a bearer token to a redirect target.
        conn.request('GET', address.path.rstrip('/') + '/models',
                     headers={'Authorization': 'Bearer ' + secret, 'Accept': 'application/json'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f'模型查询返回 HTTP {response.status}，请检查地址和密钥后重试。')
        raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError('模型列表过大，请检查中转服务。')
        data = json.loads(raw)
    except (http.client.HTTPException, OSError, UnicodeError, json.JSONDecodeError):
        raise ValueError('无法读取模型列表，请检查连接后重试。') from None
    finally:
        conn.close()
    rows = data.get('data') if isinstance(data, dict) else data
    models = {}
    if isinstance(rows, list):
        for row in rows:
            model = row.get('id') if isinstance(row, dict) else row
            if isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{1,120}', model):
                models[model] = None
    if not models:
        raise ValueError('未找到可选模型，请确认服务支持 /models。')
    return list(models)


def add_relay(name, url, model, secret):
    relay_address(url, secret)
    if not name or len(name)>80 or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,120}',model):
        raise ValueError('请填写服务名称和有效模型名。')
    STORE.mkdir(mode=0o700,exist_ok=True)
    cfg=tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    providers=cfg.get('model_providers',{})
    if any(item['name']==name for item in relays()) or any(v.get('name',k)==name for k,v in providers.items()):
        raise ValueError('名称已存在，请换一个名称。')
    import secrets
    key='desktop_relay_'+secrets.token_hex(8)
    if key in providers:
        raise ValueError('渠道标识冲突，请重试。')
    with tempfile.NamedTemporaryFile(dir=STORE,mode='w',delete=False) as f:
        json.dump(dict(id=key,name=name,url=url,model=model,secret=secret),f)
    os.replace(f.name,STORE/(key+'.json'))


def login():
    home=Path.home()
    with tempfile.TemporaryDirectory(dir=home,prefix='.channel-login-') as tmp:
        env={k:v for k,v in os.environ.items() if k not in
             ('OPENAI_API_KEY','OPENAI_BASE_URL','CODEX_API_KEY','CODEX_THREAD_ID','CODEX_SESSION_ID')}
        env['CODEX_HOME']=tmp
        result=subprocess.run([str(APP),'login','-c','cli_auth_credentials_store="file"'],
                              env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL,timeout=300)
        path=Path(tmp)/'auth.json'
        if result.returncode or not path.is_file():
            raise RuntimeError('登录未完成，请重试。')
        tokens=json.loads(path.read_text()).get('tokens') or {}
        if not tokens.get('access_token'):
            raise RuntimeError('未获得账户登录信息。')
        profiles=[home/'.codex',*home.glob('.codex-account[0-9]*')]
        for folder in profiles:
            existing=folder/'auth.json'
            if existing.is_file() and tokens.get('account_id'):
                other=json.loads(existing.read_text()).get('tokens') or {}
                if other.get('account_id')==tokens['account_id']:
                    raise RuntimeError('此账户已添加，请在浏览器中选择另一个账户。')
        path.chmod(0o600)
        for number in range(2,10000):
            target=home/f'.codex-account{number}'
            try:
                target.mkdir(mode=0o700)
            except FileExistsError:
                continue
            path.replace(target/'auth.json')
            return f'codex{number}'
        raise RuntimeError('没有可用账户编号。')


def main():
    import tkinter as tk
    from tkinter import ttk
    import concurrent.futures
    window=tk.Tk()
    window.title('添加 Codex 账户')
    card=ttk.Frame(window,padding=22)
    card.pack(fill='both',expand=True)
    hint='将在浏览器打开官方登录页。请选择要添加的账户，完成后返回此窗口。'
    status=ttk.Label(card,text=hint,wraplength=390)
    status.pack(pady=10)
    pool=concurrent.futures.ThreadPoolExecutor(1)

    def complete(task):
        if not task.done():
            window.after(250,complete,task)
            return
        window.protocol('WM_DELETE_WINDOW',window.destroy)
        try:
            name=task.result()
        except (ValueError,RuntimeError) as error:
            status.config(text=str(error))
        except Exception:
            status.config(text='操作失败，请检查网络和本地文件权限后重试。')
        else:
            status.config(text=name+' 已添加。请完全退出客户端并重新打开。')
            button.config(text='完成',command=window.destroy)
        button.config(state='normal')

    def submit():
        button.config(state='disabled')
        window.protocol('WM_DELETE_WINDOW',window.bell)
        status.config(text='等待浏览器登录，最长等待 5 分钟…')
        task=pool.submit(login)
        complete(task)
    button=ttk.Button(card,text='在浏览器登录',command=submit)
    button.pack(fill='x')
    window.mainloop()


if __name__=='__main__':
    main()
