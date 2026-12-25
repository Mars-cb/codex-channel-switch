"""Desktop-only creation of named, empty Codex conversations."""
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import runpy
import sqlite3
import sys
from functools import lru_cache
import uuid

HOME = Path.home() / '.codex'
CLIENT = Path.home() / '.local/opt/chatgpt/usr/lib/chatgpt'
EXTENSION = HOME / 'desktop-extensions/channel-switch'
BINARY = EXTENSION / 'runtime/resources/codex'


def is_desktop():
    if not BINARY.is_file():
        return False
    if os.environ.get('CODEX_CLI_PATH') == str(BINARY):
        return True
    # An app-server proxy can sit between the MCP process and the desktop.
    parent = Path('/proc') / str(os.getppid())
    try:
        for _ in range(6):
            if (parent / 'exe').resolve() in (EXTENSION / 'runtime/ChatGPT', CLIENT / 'ChatGPT'):
                return True
            pid = (parent / 'stat').read_text().rsplit(')', 1)[1].split()[1]
            parent = Path('/proc') / pid
    except (OSError, IndexError):
        pass
    return False


def desktop_listing():
    channels = runpy.run_path(str(EXTENSION / 'build.py'))['channels']()
    return {'providers': [{k: row[k] for k in ('id','name','account','removable','isDefault') if k in row}
                          for row in channels]}


@lru_cache(maxsize=1)
def setup_router():
    router = runpy.run_path(str(BINARY))['Router']
    return router([], sqlite3.connect(':memory:'))


def setup(args):
    kind = args.get('action')
    if kind == 'account':
        subprocess.Popen([sys.executable, str(EXTENSION / 'manage.py'), 'account'],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return {'opened': True}
    if kind not in ('relayKey','saveRelay','deleteRelay','relayInfo'):
        raise ValueError('未知设置')
    return setup_router().relay_setup({**args, 'desktopSetup': kind})


def create(provider, cwd, title):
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
            result = request(2, 'thread/start', **params)
            if result['thread']['modelProvider'] != provider:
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
    cwd = Path(args.get('cwd', '').strip() or '~').expanduser()
    if not cwd.is_absolute() or not cwd.is_dir():
        raise ValueError('请输入已有项目的绝对路径。')
    title = re.sub(r'[\x00-\x1f]', '', str(entries[key]['name']))[:80] + ' · 新会话'
    tid = create(key, cwd.resolve(), title)
    url = 'codex://threads/' + tid
    try:
        subprocess.run(['xdg-open', url], check=True, timeout=3,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        message = '已创建，正在打开。发送前请确认模型。'
    except (OSError, subprocess.SubprocessError):
        message = '会话已创建，请通过链接打开。'
    return dict(message=message, url=url)
