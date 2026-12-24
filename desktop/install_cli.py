"""Install the optional bridge into the existing cli_store menu."""
from pathlib import Path
import shutil

def install(folder):
    store=folder/'cli_store.py'
    source=store.read_text()
    if 'import cli_bridge' not in source:
        marker="    return {'providers':providers,"
        launch="    entry=load()['providers'].get(key)"
        if source.count(marker)!=1 or source.count(launch)!=1:
            raise RuntimeError('无法识别 CLI 菜单版本')
        source=source.replace(marker,"""    import cli_bridge
    providers.extend(p for p in cli_bridge.entries(providers[0]['model']) if p['id'] not in data['providers'])
"""+marker).replace(launch,launch+"""
    if entry is None and key.startswith(('desktop_account_', 'desktop_relay_')):
        import cli_bridge
        return cli_bridge.launch(key,model)""")
        compile(source,str(store),'exec')
        backup=folder/'cli_store.py.before-channel-sync'
        if not backup.exists():
            shutil.copy2(store,backup)
    shutil.copy2(Path(__file__).with_name('cli_bridge.py'),folder/'cli_bridge.py')
    store.write_text(source)

if __name__=='__main__':
    install(Path.home()/'.local/share/codex-cli-channel')
