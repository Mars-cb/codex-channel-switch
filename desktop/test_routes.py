import sqlite3
import tempfile
import os
from pathlib import Path
from unittest.mock import patch
import codex_proxy as proxy

tmp = tempfile.TemporaryDirectory()
home = Path(tmp.name)
os.environ['HOME'] = str(home)
for folder in ('.codex','.codex-account2','.codex-account3'):
    (home/folder).mkdir()
    (home/folder/'auth.json').write_text('{}')
config = home/'.codex/config.toml'
config.write_text('[model_providers.relay]\nbase_url="https://example.org/v1"')
proxy.EXTENSION = home
db = sqlite3.connect(':memory:')
second, third = 'desktop_account_2','desktop_account_3'
proxy.ACCOUNTS = {second:'model',third:'model'}
sent,results=[],[]

def make():
    router=proxy.Router(['app-server'],db)
    router.catalogs['relay']=(float('inf'),{'relay','gamma','delta'})
    router.write=lambda profile,msg:sent.append((profile,msg))
    router.emit=results.append
    return router

router=make()
for i,profile in enumerate((second,third)):
    router.request({'id':i,'method':'thread/start','params':{'config':{'model_provider':profile}}})
    assert sent[-1][0]==profile
    assert sent[-1][1]['params']['config']['model_provider']=='openai'
for i,profile in [(1,third),(0,second)]:
    router.receive(profile,{'id':i,'result':{'thread':{'id':str(i)}}})
    assert results[-1]['result']['thread']['modelProvider']==profile
router=make()
for i,profile in enumerate((second,third,'openai')):
    router.remember(str(i),profile,'test')
    router.request({'id':100+i,'method':'turn/start','params':{'threadId':str(i)}})
    assert sent[-1][0]==profile
for profile in (second,third):
    router.receive(profile,{'id':5,'method':'item/commandExecution/requestApproval','params':{}})
assert results[-1]['id']!=results[-2]['id']
for obj,profile in zip(results[-2:],(second,third)):
    router.request({'id':obj['id'],'result':{'decision':'decline'}})
    assert sent[-1][0]==profile and sent[-1][1]['id']==5
router.request({'id':9,'method':'thread/list','params':{}})
for i,profile in enumerate((second,third,'openai')):
    router.receive(profile,{'id':9,'result':{'data':[{'id':str(i)}]}})
assert {t['id'] for t in results[-1]['result']['data']}=={'0','1','2'}
router.request({'id':10,'method':'thread/start','params':{'config':{'model_provider':'relay'}}})
assert sent[-1][0]=='openai' and sent[-1][1]['params']['config']['model_provider']=='relay'
print('profile routing passed')

for i,profile in enumerate(('openai',second,third)):
    router.request({'id':30+i,'method':'account/rateLimits/read','params':{'desktopQuotaProfile':profile}})
    assert sent[-1][0]==profile and 'desktopQuotaProfile' not in sent[-1][1]['params']
for i,profile in reversed(list(enumerate(('openai',second,third)))):
    limits={'primary':{'usedPercent':i,'windowDurationMins':300,'resetsAt':42}}
    if profile==third:
        limits={'planType':'self_serve_business_usage_based'}
    router.receive(profile,{'id':30+i,'result':{'accountId':'private','rateLimitsByLimitId':{'codex':limits}}})
    result=results[-1]['result']
    assert result['profile']==profile and 'accountId' not in result
    if profile==third:
        assert result['metered'] and not result['windows']
    else:
        assert result['windows'][0]['usedPercent']==i
print('isolated quota reads passed')

with patch.object(proxy.subprocess,'Popen') as spawn:
    for kind in ('account',):
        router.request({'method':'account/rateLimits/read','id':71,'params':{'desktopSetup':kind}})
        assert spawn.call_args.args[0][-1]==kind
        assert results[-1]=={'id':71,'result':{'opened':True}}

# Native model queries carry the provider, but no thread ID.
for i,profile in enumerate((second,third,'openai','relay'),50):
    params={'modelProvider':profile,'cursor':'next','includeHidden':True,'limit':100}
    router.request({'id':i,'method':'model/list','params':params})
    target,request=sent[-1]
    assert target==(profile if profile in proxy.ACCOUNTS else 'openai')
    assert request['params']=={**params,'modelProvider':'relay' if profile=='relay' else 'openai'}
    assert params['modelProvider']==profile
    router.receive(target,{'id':i,'result':{'data':[{'model':profile}]}})
    if profile == 'relay':
        assert {r['model'] for r in results[-1]['result']['data']} == {'relay','gamma','delta'}
    else:
        assert results[-1]['result']['data']==[{'model':profile}]
before=len(sent)
router.request({'id':55,'method':'model/list','params':{'modelProvider':'desktop_account_99'}})
assert len(sent)==before and results[-1]['error']['code']==-32001
print('account model catalogs passed')

# Another proxy registers a conversation after the desktop is already running.
panel=make()
panel.bind(second,'new-panel-thread')
router.request({'id':201,'method':'thread/resume','params':{'threadId':'new-panel-thread'}})
assert sent[-1][0]==second
panel.bind(third,'new-panel-thread-2')
router.request({'id':202,'method':'thread/list','params':{}})
assert router.routes['new-panel-thread-2']==third
print('panel routing passed')

for active in (router,make()):
    for provider in ('openai',None,third):
        active.request({'id':301,'method':'model/list','params':{
            'desktopThread':'new-panel-thread','modelProvider':provider,'includeHidden':True}})
        target,request=sent[-1]
        assert target==second
        assert request['params']=={'modelProvider':'openai','includeHidden':True}
        active.receive(second,{'id':301,'result':{'data':[{'model':'only-on-second'}]}})
        assert results[-1]['result']['data']==[{'model':'only-on-second'}]
    active.request({'id':302,'method':'model/list','params':{'desktopThread':'primary-thread','modelProvider':'openai'}})
    assert sent[-1][0]=='openai' and 'desktopThread' not in sent[-1][1]['params']
print('active and reopened thread catalogs passed')

# Two accounts and two conversations using the same relay finish in reverse order.
channels = [(second,'alpha'),(third,'beta'),('relay','gamma'),('relay','delta')]
for i,(provider,model) in enumerate(channels):
    router.request(dict(id=400+i,method='thread/start',params=dict(config=dict(model_provider=provider,model=model))))
for i in reversed(range(len(channels))):
    provider,model=channels[i]
    owner=provider if provider in proxy.ACCOUNTS else 'openai'
    router.receive(owner,dict(id=400+i,result=dict(thread=dict(id='t'+str(i),modelProvider='openai' if owner!= 'openai' else provider))))
router=make()
for i,(provider,model) in enumerate(channels):
    tid='t'+str(i)
    router.request(dict(id=500+i,method='turn/start',params=dict(threadId=tid,collaborationMode={'settings':{}})))
    owner,request=sent[-1]
    assert owner==(provider if provider in proxy.ACCOUNTS else 'openai')
    assert request['params']['model']==request['params']['collaborationMode']['settings']['model']==model
    assert router.binding(tid)==(provider,model)
    router.request(dict(id=600+i,method='model/list',params=dict(desktopThread=tid,modelProvider='openai')))
    assert sent[-1][1]['params']['modelProvider']==('openai' if provider in proxy.ACCOUNTS else provider)

def blocked(tid,**params):
    before=len(sent)
    router.request(dict(id=900,method='turn/start',params=dict(threadId=tid,**params)))
    assert len(sent)==before and 'error' in results[-1]

blocked('t2',model='delta')
blocked('t0',collaborationMode={'settings':{'model':'beta'}})
blocked('t2',modelProvider='openai')
blocked('unknown')
router.request(dict(id=800,method='thread/settings/update',params=dict(threadId='t2',model='changed')))
blocked('t2')
router.receive('openai',dict(id=800,result={}))
assert make().binding('t2')==('relay','changed') and make().binding('t3')==('relay','delta')
router.request(dict(id=801,method='thread/settings/update',params=dict(threadId='t2',model='failed')))
router.receive('openai',dict(id=801,error={'code':-1}))
assert make().binding('t2')==('relay','changed')
router.request(dict(id=802,method='thread/resume',params=dict(threadId='t2',model='delta')))
assert sent[-1][1]['params']['model']=='changed' and sent[-1][1]['params']['modelProvider']=='relay'
config.write_text('')
blocked('t2')
(home/'.codex-account2/auth.json').unlink()
blocked('t0')
print('account and relay model isolation passed')

# Read existing conversations without borrowing the current default provider.
relay_id='desktop_relay_0123456789abcdef'
(home/'relays').mkdir()
path=home/'relays'/(relay_id+'.json')
path.write_text(proxy.json.dumps({'id':relay_id}))
legacy=sqlite3.connect(home/'.codex/state_5.sqlite')
legacy.execute('CREATE TABLE threads(id TEXT,model_provider TEXT,model TEXT)')
legacy.execute('INSERT INTO threads VALUES (?,?,?)',('legacy',relay_id,'legacy-model'))
legacy.commit()
legacy.close()
router.request(dict(id=901,method='thread/resume',params={'threadId':'legacy'}))
assert sent[-1][1]['params']['modelProvider']==relay_id
assert sent[-1][1]['params']['model']=='legacy-model'
router.receive('openai',dict(id=901,result={'thread':{'id':'legacy','modelProvider':relay_id}}))
assert make().binding('legacy')==(relay_id,'legacy-model')
path.unlink()
blocked('legacy')
print('legacy relay recovery and removal passed')

# Relay IDs determine membership, native rows supply metadata.
entry={'id':relay_id,'url':'http://localhost:1234/v1','secret':'dummy'}
path.write_text(proxy.json.dumps(entry))
router.relays[relay_id]=entry
router.remember('filtered',relay_id,'not-advertised')
with patch.object(proxy,'relay_models',return_value=dict.fromkeys(['allowed','relay-only'])):
    router.request(dict(id=910,method='model/list',params={'desktopThread':'filtered','modelProvider':'openai'}))
    event,data=router.events.get(timeout=2)
    assert event is proxy.CATALOG_READY
    router.catalog_ready(*data)
assert sent[-1][1]['params']=={'modelProvider':relay_id}
rows=[{'model':'not-advertised','isDefault':True},{'model':'allowed','isDefault':False,'displayName':'Allowed'}]
router.receive('openai',dict(id=910,result={'data':rows,'nextCursor':None}))
known, custom = results[-1]['result']['data']
assert known == {'model':'allowed','isDefault':True,'displayName':'Allowed'}
assert custom['id'] == custom['displayName'] == custom['model'] == 'relay-only'
assert not custom['hidden'] and not custom['isDefault']
assert custom['defaultReasoningEffort'] == 'none'
assert [item['reasoningEffort'] for item in custom['supportedReasoningEfforts']] == [
    'none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra']
native = dict(model='known', isDefault=True, defaultReasoningEffort='low',
              supportedReasoningEfforts=[dict(reasoningEffort='low',description='')])
assert proxy.relay_catalog({'data':[native]}, ['known'])['data'] == [native]
only = proxy.relay_catalog({'data':[], 'nextCursor':'more'}, ['custom'])
assert only['data'][0]['isDefault'] and only['nextCursor'] is None
mixed = proxy.relay_catalog({'data':[dict(model='a',hidden=True,isDefault=True)]}, ['b','a'])
assert [r['model'] for r in mixed['data']] == ['b','a']
assert not mixed['data'][1]['hidden'] and not mixed['data'][0]['isDefault']
blocked('filtered')
before=len(sent)
router.request(dict(id=911,method='thread/settings/update',params={'threadId':'filtered','model':'not-advertised'}))
router.request(dict(id=912,method='thread/start',params={'modelProvider':relay_id,'model':'not-advertised'}))
assert len(sent)==before and all('error' in r for r in results[-2:])
router.request(dict(id=913,method='thread/settings/update',params={'threadId':'filtered','model':'allowed'}))
router.receive('openai',dict(id=913,result={}))
router.request(dict(id=914,method='turn/start',params={'threadId':'filtered'}))
assert sent[-1][1]['params']['model']=='allowed'
router.catalogs[relay_id]=(float('inf'),None)
blocked('filtered')
print('relay model validation passed')

config.write_text('[model_providers.company]\nbase_url="https://example.org/v1"\nenv_key="TEST_COMPANY_KEY"')
router.remember('company-chat','company','custom')
with patch.dict(os.environ,TEST_COMPANY_KEY='dummy'), patch.object(proxy.http.client,'HTTPSConnection') as client:
    response = client.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = b'{"data":[{"id":"custom"},{"id":"other"},{"id":"custom"}]}'
    for key, params in [(920,dict(modelProvider='company')),
                        (921,dict(modelProvider='openai',desktopThread='company-chat'))]:
        router.request(dict(id=key,method='model/list',params=params))
        if key == 920:
            event,data=router.events.get(timeout=2)
            assert event is proxy.CATALOG_READY
            router.catalog_ready(*data)
        assert sent[-1][1]['params']==dict(modelProvider='company')
        router.receive('openai',dict(id=key,result={'data':[{'model':'gpt'}]}))
        assert [r['model'] for r in results[-1]['result']['data']]==['custom','other']
    client.return_value.request.assert_called_once_with('GET','/v1/models',headers={'Authorization':'Bearer dummy'})
print('TOML relay draft, history and cache passed')

# Reopen the routing database after settings changes without sending another turn.
with tempfile.TemporaryDirectory() as directory:
    database = Path(directory)/'routes.sqlite'
    disk = sqlite3.connect(database)
    active = proxy.Router(['app-server'],disk)
    active.write = lambda profile,msg: sent.append((profile,msg))
    active.emit = results.append
    for key, tid, effort in [(931,'one','high'),(932,'two','none'),(933,'one','low')]:
        active.remember(tid,'company','custom')
        active.request(dict(id=key,method='thread/settings/update',params=dict(threadId=tid,effort=effort)))
        response = {'error':{'code':-1,'message':'failed'}} if key==933 else {'result':{}}
        active.receive('openai',dict(id=key,**response))
    disk.close()
    disk = sqlite3.connect(database)
    reopened = proxy.Router(['app-server'],disk)
    reopened.write = active.write
    reopened.emit = results.append
    for key, tid, effort in [(934,'two','none'),(935,'one','high')]:
        reopened.request(dict(id=key,method='thread/resume',params=dict(
            threadId=tid,config=dict(model_reasoning_effort='medium'))))
        assert sent[-1][1]['params']['config']['model_reasoning_effort']==effort
    disk.close()
print('restart effort isolation and rejected settings passed')
