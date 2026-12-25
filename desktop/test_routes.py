import sqlite3
import codex_proxy as proxy

db = sqlite3.connect(':memory:')
second, third = 'desktop_account_2','desktop_account_3'
proxy.ACCOUNTS = {second:'model',third:'model'}
sent,results=[],[]

def make():
    router=proxy.Router(['app-server'],db)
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

from unittest.mock import patch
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
