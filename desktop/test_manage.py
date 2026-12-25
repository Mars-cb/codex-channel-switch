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
    manage.add_relay('Test','https://example.com/v1','dummy-key')
    env={}
    args=proxy.relay_args(env)
    assert 'dummy-key' not in str(args)+str(build.channels())
    assert list(env.values())==['dummy-key']
    assert next(manage.STORE.iterdir()).stat().st_mode & 0o777==0o600
    for url in ('http://example.com','https://u:p@example.com','https://example.com?key=test'):
        try:
            manage.add_relay('Other',url,'dummy-key')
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
    manage.add_relay('Test','https://example.com/v1','dummy-key')
    (home/'.codex-account2').mkdir()
    (home/'.codex-account2/auth.json').write_text('{}')
    relay,account=cli_bridge.entries('demo')
    opts,env=cli_bridge.launch(relay['id'],relay['model'])
    assert not any(x.startswith('model=') for x in opts)
    assert 'dummy-key' not in str(opts)+str(relay)
    assert env['CODEX_CLI_CHANNEL_TOKEN']=='dummy-key'
    opts,env=cli_bridge.launch(account['id'],'demo')
    assert env['CODEX_HOME']==str(home/'.codex-account2')
print('CLI channel bridge passed')

import sqlite3
import base64
import shutil
import subprocess
with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,HOME=tmp):
    home=Path(tmp)
    (home/'.codex').mkdir()
    (home/'.codex/config.toml').write_text('')
    proxy.EXTENSION=home
    shutil.copy2(Path(__file__).with_name('manage.py'),home)
    router=proxy.Router([],sqlite3.connect(':memory:'))
    public=router.relay_setup({'desktopSetup':'relayKey'})['key']
    pem=home/'test.der'
    pem.write_bytes(base64.b64decode(public))
    encrypted=subprocess.check_output(['openssl','pkeyutl','-encrypt','-pubin','-keyform','DER',
        '-inkey',str(pem),'-pkeyopt','rsa_padding_mode:oaep','-pkeyopt','rsa_oaep_md:sha256',
        '-pkeyopt','rsa_mgf1_md:sha256'],input=b'dummy-secret')
    request=dict(desktopSetup='saveRelay',name='demo',url='https://example.com/v1',
                 sealed=base64.b64encode(encrypted).decode())
    assert router.relay_setup(request)['saved']
    assert 'model' not in json.loads(next((home/'relays').glob('*.json')).read_text())
    assert not router.relay_setup(request)['saved']
    assert json.loads(next((home/'relays').glob('*.json')).read_text())['secret']=='dummy-secret'
    path=next((home/'relays').glob('*.json'))
    for invalid in ('../config','openai','desktop_relay_../../etc'):
        try:
            router.relay_setup(dict(desktopSetup='deleteRelay',id=invalid))
        except ValueError:
            continue
        raise AssertionError(invalid)
    assert path.exists()
    for _ in range(2):
        assert router.relay_setup(dict(desktopSetup='deleteRelay',id=path.stem))['deleted']
        assert not path.exists()
    router.relay_key.cleanup()
print('encrypted relay setup passed')

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,HOME=tmp):
    home=Path(tmp)
    config=home/'.codex/config.toml'
    config.parent.mkdir()
    manage.STORE=home/'relays'
    key='axonhub-responses'
    url='https://example.com/v1'
    config.write_text('model_provider = "axonhub-responses"\n'
                      '[model_providers.axonhub-responses]\n'
                      'name = "AxonHub"\nbase_url = "https://example.com/v1"\n'
                      'experimental_bearer_token = "fake"\nwire_api = "responses"\n'
                      '[other]\nkey = 123\n')
    assert manage.relay_info(key)=={'url':url}
    manage.add_relay('edited',url,'',key)
    assert 'experimental_bearer_token = "fake"' in config.read_text()
    manage.add_relay('edited','https://example.net/v1','new-key',key)
    assert 'new-key' in config.read_text()
    manage.add_relay('local',url,'fake')
    local=next(manage.relays())['id']
    manage.add_relay('rename',url,'',local)
    assert next(manage.relays())['secret']=='fake'
    for op in (lambda:manage.delete_relay(key),lambda:manage.add_relay('rename','https://new.example.org','',local)):
        try:
            op()
        except ValueError:
            continue
        raise AssertionError('expected guard')
    manage.delete_relay(key,True)
    assert manage.tomllib.loads(config.read_text())=={'model_provider':'openai','other':{'key':123}}
print('relay edits and default deletion passed')
