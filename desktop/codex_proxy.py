#!/usr/bin/env python3.11
import json
import os
import signal
import subprocess
import sys
import threading
import tomllib
from pathlib import Path

ORIGINAL = Path('__CODEX_ORIGINAL__')


def codex_home():
    return Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex').expanduser()


def channel_model(provider):
    if provider == 'openai':
        return ''
    try:
        mapping = json.loads(
            (codex_home() / 'channel-switch.json').read_text(encoding='utf-8')
        )
    except (OSError, ValueError):
        mapping = {}
    if not isinstance(mapping, dict):
        mapping = {}
    model = mapping.get(provider, '')
    return model if isinstance(model, str) else ''


def transform_request(raw, pending):
    try:
        message = json.loads(raw)
    except Exception:
        return raw
    if not isinstance(message, dict) or 'method' not in message:
        return raw
    method = message.get('method')
    params = message.get('params')
    if method == 'thread/start' and isinstance(params, dict):
        provider = params.get('modelProvider') or _active_provider()
        if provider != 'openai':
            model = channel_model(provider)
            if model:
                message['params'] = {
                    **params,
                    'modelProvider': provider,
                    'model': model,
                    'allowProviderModelFallback': False,
                }
    elif method == 'model/list' and 'id' in message:
        params = message.get('params') if isinstance(message.get('params'), dict) else {}
        pending[message['id']] = params.get('modelProvider') or _active_provider()
    return json.dumps(message, ensure_ascii=False, separators=(',', ':')) + '\n'


def _active_provider():
    try:
        config = tomllib.loads((codex_home() / 'config.toml').read_text(encoding='utf-8'))
        return config.get('model_provider', 'openai')
    except (OSError, ValueError):
        return 'openai'


def transform_response(raw, pending):
    try:
        message = json.loads(raw)
    except Exception:
        return raw
    request_id = message.get('id')
    if (
        not isinstance(message, dict)
        or not isinstance(pending, dict)
        or request_id not in pending
        or 'result' not in message
    ):
        return raw
    model = channel_model(pending.pop(request_id, ''))
    result = message.get('result')
    data = result.get('data') if isinstance(result, dict) else None
    if not model or not isinstance(data, list):
        return raw
    template = data[0] if data and isinstance(data[0], dict) else {}
    result['data'] = [{
        **template,
        'id': model,
        'model': model,
        'displayName': model,
        'description': 'Provider default model',
        'hidden': False,
        'isDefault': True,
    }]
    result['nextCursor'] = None
    return json.dumps(message, ensure_ascii=False, separators=(',', ':')) + '\n'


def pump(source, destination, transform=None, pending=None):
    try:
        for raw in iter(source.readline, ''):
            if transform is not None:
                raw = transform(raw, pending)
            destination.write(raw)
            destination.flush()
    except (BrokenPipeError, OSError):
        pass
    finally:
        try:
            destination.close()
        except (BrokenPipeError, OSError):
            pass


def main():
    args = sys.argv[1:]
    if args and args[0] != 'app-server':
        os.execv(str(ORIGINAL), [str(ORIGINAL), *args])
    pending = {}
    process = subprocess.Popen(
        [str(ORIGINAL), *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    stdin_thread = threading.Thread(
        target=pump,
        args=(sys.stdin, process.stdin, transform_request, pending),
        daemon=True,
    )
    stdout_thread = threading.Thread(
        target=pump,
        args=(process.stdout, sys.stdout, transform_response, pending),
        daemon=True,
    )
    stderr_thread = threading.Thread(
        target=pump,
        args=(process.stderr, sys.stderr),
        daemon=True,
    )
    stdin_thread.start()
    stdout_thread.start()
    stderr_thread.start()

    def stop(*_):
        if process.poll() is None:
            process.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    stdin_thread.join()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
    stdout_thread.join(timeout=2)
    stderr_thread.join(timeout=2)
    raise SystemExit(process.returncode or 0)


if __name__ == '__main__':
    main()
