"""Expose desktop additions to the optional terminal chooser, without copying credentials."""
import json
import os
import re
import tomllib
from pathlib import Path


def entries(default):
    home=Path.home()
    for path in sorted((home/'.codex/desktop-extensions/channel-switch/relays').glob('*.json')):
        if re.fullmatch(r'desktop_relay_[0-9a-f]{16}',path.stem):
            data=json.loads(path.read_text())
            yield dict(id=path.stem,name=data['name'],model=data.get('model') or 'auto')
    for path in sorted(home.glob('.codex-account[0-9]*')):
        number=path.name.removeprefix('.codex-account')
        if number.isdecimal() and (path/'auth.json').is_file():
            try:
                model=tomllib.loads((path/'config.toml').read_text()).get('model')
            except (OSError,ValueError):
                model=None
            yield dict(id='desktop_account_'+number,name='codex'+number,model=model or default)


def launch(key,model):
    env=os.environ.copy()
    opts=['-c','model='+json.dumps(model)]
    if re.fullmatch(r'desktop_account_[0-9]+',key):
        home=Path.home()/('.codex-account'+key.removeprefix('desktop_account_'))
        if not (home/'auth.json').is_file():
            raise ValueError('账号未登录')
        env['CODEX_HOME']=str(home)
        for name in ('OPENAI_API_KEY','CODEX_API_KEY','OPENAI_BASE_URL','CODEX_SESSION_ID','CODEX_THREAD_ID'):
            env.pop(name,None)
        return opts+['-c','model_provider="openai"'],env
    if not re.fullmatch(r'desktop_relay_[0-9a-f]{16}',key):
        raise ValueError('渠道不存在')
    path=Path.home()/'.codex/desktop-extensions/channel-switch/relays'/(key+'.json')
    data=json.loads(path.read_text())
    if model=='auto' and not data.get('model'):
        opts=[]
    env['CODEX_CLI_CHANNEL_TOKEN']=data['secret']
    opts+=['-c','model_provider='+json.dumps(key)]
    for field,value in dict(name=data['name'],base_url=data['url'],wire_api='responses',env_key='CODEX_CLI_CHANNEL_TOKEN').items():
        opts+=['-c',f'model_providers.{key}.{field}='+json.dumps(value,ensure_ascii=False)]
    return opts,env
