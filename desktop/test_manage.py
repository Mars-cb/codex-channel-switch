import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import manage
import build
import codex_proxy as proxy

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,HOME=tmp):
    home=Path(tmp)
    config=home/'.codex/config.toml'
    config.parent.mkdir()
    config.write_text('model="test"')
    manage.STORE=home/'relays'
    proxy.EXTENSION=build.ROOT=home
    build.MODELS=home/'models.json'
    manage.add_relay('Test','https://example.com/v1','test','dummy-key')
    env={}
    args=proxy.relay_args(env)
    assert 'dummy-key' not in str(args)+str(build.channels())
    assert list(env.values())==['dummy-key']
    assert next(manage.STORE.iterdir()).stat().st_mode & 0o777==0o600
    for url in ('http://example.com','https://u:p@example.com','https://example.com?key=test'):
        try:
            manage.add_relay('Other',url,'test','dummy-key')
        except ValueError:
            pass
        else:
            raise AssertionError(url)
    def fake_login(cmd,env,**kwargs):
        target=Path(env['CODEX_HOME'])
        assert target.parent==home and target!=config.parent
        (target/'auth.json').write_text(json.dumps({'tokens':{'account_id':'a','access_token':'fake'}}))
        return SimpleNamespace(returncode=0)
    with patch.object(manage.subprocess,'run',fake_login):
        assert manage.login()=='codex2'
        try:
            manage.login()
        except RuntimeError:
            pass
        else:
            raise AssertionError('duplicate login')
    assert [c['name'] for c in build.channels()]==['codex','codex2','Test']
    assert config.read_text()=='model="test"'
    assert not (home/'.codex-account3').exists()
print('desktop setup isolation passed')

import cli_bridge
with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,HOME=tmp):
    home=Path(tmp)
    manage.STORE=home/'.codex/desktop-extensions/channel-switch/relays'
    manage.STORE.parent.mkdir(parents=True)
    (home/'.codex/config.toml').write_text('')
    manage.add_relay('Test','https://example.com/v1','demo','dummy-key')
    (home/'.codex-account2').mkdir()
    (home/'.codex-account2/auth.json').write_text('{}')
    relay,account=cli_bridge.entries('demo')
    opts,env=cli_bridge.launch(relay['id'],'demo')
    assert 'dummy-key' not in str(opts)+str(relay)
    assert env['CODEX_CLI_CHANNEL_TOKEN']=='dummy-key'
    opts,env=cli_bridge.launch(account['id'],'demo')
    assert env['CODEX_HOME']==str(home/'.codex-account2')
print('CLI channel bridge passed')
