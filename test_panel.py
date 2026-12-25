"""Exercise the desktop plugin against a disposable extension and profile."""
import json
import os
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
    home = Path(tmp)
    ext = home / '.codex/desktop-extensions/channel-switch'
    binary = ext / 'runtime/resources/codex'
    binary.parent.mkdir(parents=True)
    os.environ['CODEX_CLI_PATH'] = str(binary)
    src = Path(__file__).parent / 'desktop'
    for name in ('manage.py', 'build.py'):
        shutil.copy(src / name, ext)
    shutil.copy(src / 'codex_proxy.py', binary)
    (home / '.codex/config.toml').write_text('')
    profile = home / '.codex-account2'
    profile.mkdir()
    (profile / 'auth.json').write_text('{}')
    import server
    import desktop_channel
    assert server.DESKTOP
    definitions = {t['name']: t for t in server.tools()}
    assert 'channel_select' not in definitions and 'channel_add' not in definitions
    assert 'model' not in definitions['channel_new_chat']['inputSchema']['properties']
    assert definitions['channel_setup']['_meta']['ui']['visibility'] == ['app']
    import runpy
    runpy.run_path(str(ext / 'manage.py'))['add_relay']('demo','https://example.org/v1','dummy-secret')
    data = server.tool('channel_list', {})['structuredContent']
    assert 'dummy-secret' not in json.dumps(data)
    assert [p['name'] for p in data['providers']] == ['codex','codex2','demo']
    relay = data['providers'][-1]
    assert relay['removable']
    with patch.object(desktop_channel,'create',return_value='demo') as create, patch('subprocess.run'):
        assert not server.tool('channel_new_chat',{'provider':'desktop_account_2'})['isError']
        assert create.call_args.args[0] == 'desktop_account_2'
    assert server.tool('channel_setup',dict(action='deleteRelay',id=relay['id']))['structuredContent']['deleted']
    assert len(server.listing()['providers']) == 2
    assert server.tool('channel_new_chat',{'provider':relay['id']})['isError']
print('desktop plugin panel passed')
