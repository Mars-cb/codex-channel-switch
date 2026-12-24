import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from codex_proxy import desktop_args

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, CODEX_HOME=tmp):
    home = Path(tmp)
    config = home / 'config.toml'
    config.write_text('model_provider="relay"\nmodel="mythos"\n')
    original = config.read_bytes()
    (home / 'channel-switch.json').write_text(json.dumps({'openai':'account-model','relay':'mythos'}))
    for args in (['app-server'], ['-c','features.code_mode_host=true','app-server','--startup-oauth']):
        assert desktop_args(args) == args + ['-c','model_provider="openai"','-c','model="account-model"']
    assert desktop_args(['--version']) == ['--version']
    assert config.read_bytes() == original
print('desktop account isolation passed')
