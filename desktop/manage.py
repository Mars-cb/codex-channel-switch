"""Local desktop-only channel setup. No secrets pass through renderer RPC."""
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


def provider(key):
    cfg = tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    entry = cfg.get('model_providers', {}).get(key)
    if key == 'openai' or not isinstance(key, str) or not key:
        raise ValueError('无效的中转服务')
    if entry is not None and not entry.get('base_url'):
        raise ValueError('该渠道不支持编辑')
    return entry


def local_path(key):
    if not re.fullmatch(r'desktop_relay_[0-9a-f]{16}', key):
        raise ValueError('无效的中转服务')
    path = STORE / (key + '.json')
    if STORE.is_symlink() or path.is_symlink():
        raise ValueError('中转配置不匹配')
    return path


def local_entry(path):
    entry = json.loads(path.read_text())
    if entry['id'] != path.stem:
        raise ValueError('中转配置不匹配')
    return entry


def relay_info(key):
    entry = provider(key)
    url = entry['base_url'] if entry else local_entry(local_path(key))['url']
    address = urlsplit(url)
    if address.username is not None or address.query or address.fragment:
        raise ValueError('请在配置文件中修改包含认证参数的地址。')
    return {'url': url}


def rewrite_provider(key, changes=None, confirm_default=False):
    # Only commit if parsing the result reproduces exactly the intended changes.
    path = Path.home()/'.codex/config.toml'
    original = path.read_bytes()
    text = original.decode()
    cfg = tomllib.loads(text)
    providers = cfg['model_providers']
    section = re.search(r'(?m)^\s*\[model_providers\.(?:'+re.escape(key)+'|'+
                        re.escape(json.dumps(key))+r")\][ \t]*(?:#.*)?$", text)
    if not section or path.is_symlink():
        raise ValueError('请在配置文件中修改此渠道。')
    end = re.search(r'(?m)^[ \t]*\[', text[section.end():])
    stop = section.end() + end.start() if end else len(text)
    if changes is None:
        if any(p.get('model_provider') == key for p in cfg.get('profiles', {}).values()):
            raise ValueError('配置中的 profile 正在使用此渠道，请先切换。')
        del providers[key]
        text = text[:section.start()] + '\n' + text[stop:]
        if not providers and 'model_providers' not in tomllib.loads(text):
            del cfg['model_providers']
        if cfg.get('model_provider') == key:
            if not confirm_default:
                raise ValueError('这是默认渠道，请刷新后确认切回主账户。')
            cfg['model_provider'] = 'openai'
            text = re.sub(r'(?m)^[ \t]*model_provider\s*=.*$', 'model_provider = "openai"', text, count=1)
    else:
        body = text[section.end():stop]
        for field, value in changes.items():
            line = field + ' = ' + json.dumps(value, ensure_ascii=False)
            body, count = re.subn(r'(?m)^[ \t]*'+field+r'[ \t]*=.*$', lambda _: line, body, count=1)
            if not count:
                body = '\n' + line + body
        providers[key].update(changes)
        text = text[:section.end()] + body + text[stop:]
    if tomllib.loads(text) != cfg or path.read_bytes() != original:
        raise ValueError('配置已变化或格式不支持，未写入。')
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(text.encode())
    os.replace(f.name, path)


def delete_relay(key, confirm_default=False):
    if provider(key):
        return rewrite_provider(key, confirm_default=confirm_default)
    path = local_path(key)
    try:
        local_entry(path)
        path.unlink()
    except FileNotFoundError:
        pass


def relays():
    for path in sorted(STORE.glob('*.json')):
        yield json.loads(path.read_text())


def add_relay(name, url, secret, edit=None):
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
    if not name or len(name)>80:
        raise ValueError('请填写有效服务名称。')
    entry = provider(edit) if edit else None
    local_data = local_entry(local_path(edit)) if edit and not entry else {}
    if edit and not secret and url != (entry['base_url'] if entry else local_data['url']):
        raise ValueError('更改地址时请重新输入 API Key。')
    if (not edit and not secret) or (secret and (not secret.isascii() or not secret.isprintable())):
        raise ValueError('请填写有效 API Key。')
    STORE.mkdir(mode=0o700,exist_ok=True)
    cfg=tomllib.loads((Path.home()/'.codex/config.toml').read_text())
    providers=cfg.get('model_providers',{})
    if any(item['name']==name and item['id']!=edit for item in relays()) or any(v.get('name',k)==name and k!=edit for k,v in providers.items()):
        raise ValueError('名称已存在，请换一个名称。')
    if entry:
        changes = dict(name=name, base_url=url)
        if secret:
            if 'env_key' in entry or 'auth' in entry:
                raise ValueError('此渠道使用外部认证，请在原认证来源修改密钥。')
            changes['experimental_bearer_token'] = secret
        return rewrite_provider(edit, changes)
    import secrets
    key=edit or 'desktop_relay_'+secrets.token_hex(8)
    if key in providers:
        raise ValueError('渠道标识冲突，请重试。')
    with tempfile.NamedTemporaryFile(dir=STORE,mode='w',delete=False) as f:
        json.dump({**local_data, "id":key,"name":name,"url":url,"secret":secret or local_data["secret"]},f)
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
