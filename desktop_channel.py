"""Desktop-only creation of named, empty Codex conversations."""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid

HOME = Path.home() / '.codex'
CLIENT = Path.home() / '.local/opt/chatgpt/usr/lib/chatgpt'
BINARY = CLIENT / 'resources/codex'


def is_desktop():
    try:
        parent = Path('/proc') / str(os.getppid())
        grandparent = int((parent / 'stat').read_text().rsplit(')', 1)[1].split()[1])
        return ((parent / 'exe').resolve() == BINARY.resolve()
                and Path(f'/proc/{grandparent}/exe').resolve() in {(CLIENT / 'ChatGPT').resolve(), (HOME / 'desktop-extensions/channel-switch/runtime/ChatGPT').resolve()}
                and Path(os.environ.get('CODEX_HOME') or HOME).resolve() == HOME.resolve())
    except (OSError, ValueError, IndexError):
        return False


def create(provider, cwd, title, model):
    # Use the desktop binary. Never write default provider or send a turn.
    with subprocess.Popen([str(BINARY), 'app-server'], cwd=str(HOME),
                          env=dict(os.environ, CODEX_HOME=str(HOME)),
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as proc:
        timer = threading.Timer(15, proc.kill)
        timer.start()
        try:
            def send(message):
                print(json.dumps(message), file=proc.stdin, flush=True)

            def request(number, method, **params):
                send(dict(id=number, method=method, params=params))
                for line in proc.stdout:
                    reply = json.loads(line)
                    if 'method' in reply:
                        if 'id' in reply:
                            send(dict(id=reply['id'], error=dict(code=-32601, message='Unsupported')))
                        continue
                    if reply.get('id') == number:
                        if 'error' in reply:
                            raise ValueError(f'{method} 失败，请检查渠道配置和项目目录。')
                        return reply['result']
                raise ValueError('桌面会话服务超时或退出。')

            request(1, 'initialize', clientInfo=dict(name='desktop_channels', version='1.0'))
            send(dict(method='initialized'))
            params = dict(modelProvider=provider, cwd=str(cwd))
            if model: params['model'] = model
            result = request(2, 'thread/start', **params)
            if (result['modelProvider'] != provider or result['thread']['modelProvider'] != provider
                    or (model and (result['model'] != model or result['thread']['model'] != model))):
                raise ValueError('服务返回的渠道不匹配，已取消打开。')
            tid = str(uuid.UUID(result['thread']['id']))
            request(3, 'thread/name/set', threadId=tid, name=title)
            return tid
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
            timer.cancel()


def open_chat(args, providers):
    key = args.get('provider')
    entries = {entry['id']: entry for entry in providers}
    if key not in entries or not is_desktop():
        raise ValueError('请在主客户端中重新选择已有渠道。')
    model = str(args.get('model') or entries[key]['model'] or '').strip()
    if not model:
        raise ValueError('请先为该渠道设置模型。')
    cwd = Path(args.get('cwd', '').strip() or '~').expanduser()
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError('请输入已有项目的绝对路径。')
    title = re.sub(r'[\x00-\x1f]', '', str(entries[key]['name']))[:80] + ' · 新会话'
    tid = create(key, cwd.resolve(), title, model)
    url = 'codex://threads/' + tid
    try:
        subprocess.run(['xdg-open', url], check=True, timeout=3,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        message = '已创建，正在打开。发送前请确认模型。'
    except (OSError, subprocess.SubprocessError):
        message = '会话已创建，请通过链接打开。'
    return dict(message=message, url=url)
