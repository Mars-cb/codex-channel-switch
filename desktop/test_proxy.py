import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        codex_home = root / 'home'
        codex_home.mkdir()
        (codex_home / 'config.toml').write_text(
            'model = "gpt-6.3-astra"\nmodel_provider = "axonhub-responses"\n'
        )
        (codex_home / 'channel-switch.json').write_text(
            json.dumps({'axonhub-responses': 'mythos'})
        )
        original = root / 'original.py'
        original.write_text(f'''#!{sys.executable}
import json
import sys
for line in sys.stdin:
    request = json.loads(line)
    if request.get("method") == "thread/start":
        result = {{"model": request["params"]["model"], "provider": request["params"]["modelProvider"]}}
    else:
        result = {{"data": [{{"id": "gpt-6.3-astra", "model": "gpt-6.3-astra"}}], "nextCursor": "more"}}
    print(json.dumps({{"jsonrpc": "2.0", "id": request["id"], "result": result}}), flush=True)
''')
        proxy = root / 'proxy.py'
        proxy.write_text(
            (ROOT / 'codex_proxy.py').read_text().replace(
                '__CODEX_ORIGINAL__', str(original)
            )
        )
        original.chmod(0o755)
        proxy.chmod(0o755)
        env = {**os.environ, 'CODEX_HOME': str(codex_home)}
        app_server_args = [str(proxy), '-c', 'features.code_mode_host=true', 'app-server']
        with subprocess.Popen(
            app_server_args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, bufsize=1, env=env,
        ) as process:
            process.stdin.write(json.dumps({
                'jsonrpc': '2.0', 'id': 1, 'method': 'thread/start',
                'params': {'modelProvider': 'axonhub-responses', 'model': 'gpt-6.3-astra'},
            }) + '\n')
            started = json.loads(process.stdout.readline())
            assert started['result'] == {
                'model': 'mythos', 'provider': 'axonhub-responses',
            }, started
            process.stdin.write(json.dumps({
                'jsonrpc': '2.0', 'id': 2, 'method': 'model/list',
                'params': {'modelProvider': 'axonhub-responses'},
            }) + '\n')
            listed = json.loads(process.stdout.readline())
            assert listed['result']['data'][0]['model'] == 'mythos', listed
            assert listed['result'].get('nextCursor') is None, listed
            process.stdin.close()
        assert process.wait(timeout=5) == 0
        with subprocess.Popen(
            [str(proxy), '--version'], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
        ) as cli_process:
            cli_stdout, _ = cli_process.communicate(timeout=5)
        assert cli_process.returncode == 0
        assert 'original-cli' not in cli_stdout
        print('proxy passed')


if __name__ == '__main__':
    main()
