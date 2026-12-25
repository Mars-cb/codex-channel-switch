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
    request=dict(desktopSetup='saveRelay',name='demo',url='https://example.com/v1',model='demo',
                 sealed=base64.b64encode(encrypted).decode())
    query=dict(request,desktopSetup='relayModels')
    with patch('http.client.HTTPSConnection') as transport:
        conn=transport.return_value
        result=conn.getresponse.return_value
        result.status=200
        result.read.return_value=b'{"data":[{"id":"demo"},{"id":"demo"},{"id":"other"}]}'
        router.request({'id':123,'method':'account/rateLimits/read','params':query})
        source,reply=router.events.get(timeout=5)
        assert source=='relayModels' and reply=={'id':123,'result':{'models':['demo','other']}}
        conn.request.assert_called_once_with('GET','/v1/models',headers={'Authorization':'Bearer dummy-secret','Accept':'application/json'})
        for code in (302,401,503):
            result.status=code
            conn.request.reset_mock()
            response=router.relay_setup(query)
            assert str(code) in response['message'] and 'dummy-secret' not in str(response)
            assert conn.request.call_count==1
        result.status=200
        result.read.return_value=b'{"data":[]}'
        assert not router.relay_setup(query).get('models')
        assert not (home/'relays').exists()
    assert router.relay_setup(request)['saved']
    assert not router.relay_setup(request)['saved']
    assert json.loads(next((home/'relays').glob('*.json')).read_text())['secret']=='dummy-secret'
    router.relay_key.cleanup()
print('encrypted relay setup passed')
