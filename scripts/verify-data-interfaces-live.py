"""Authorized synthetic production API acceptance. No deletion, raw secrets or automatic POST retry."""
import copy
import hashlib
import io
import json
import re
import sys
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import requests

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://agent.purelamp.uk/api/v1'
ORIGIN = 'https://agent.purelamp.uk'
RUN = 'data-api-20261026-' + uuid.uuid4().hex[:10]
OUT = ROOT / '.test-runs' / RUN
OUT.mkdir(parents=True)
SESSION = requests.Session()
SESSION.headers['Origin'] = ORIGIN
RESULTS = []
STATE = {'run': RUN, 'output': str(OUT), 'assets': [], 'task_id': None, 'version_id': None}


def record(name, ok, **evidence):
    item = {'check': name, 'result': 'PASS' if ok is True else 'FAIL' if ok is False else 'BLOCKED', **evidence}
    RESULTS.append(item)
    (OUT / 'results.json').write_text(json.dumps({'state': STATE, 'checks': RESULTS}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(item, ensure_ascii=True), flush=True)
    return ok


def call(method, path, *, external=False, **kwargs):
    url = path if external else BASE + path
    if urlparse(url).hostname not in {'agent.purelamp.uk', 'api-agent.purelamp.uk'}:
        raise ValueError('unexpected_destination')
    return (requests if external else SESSION).request(method, url, timeout=75, **kwargs)


def expect(name, response, statuses):
    return record(name, response.status_code in statuses, status=response.status_code, expected=statuses)


def wait_task(identifier, seconds=240):
    end, previous = time.monotonic() + seconds, None
    while time.monotonic() < end:
        response = call('GET', '/workbench/tasks/' + identifier)
        if not response.ok:
            expect('task polling', response, [200])
            return None
        task = response.json()
        if task['status'] != previous:
            print(json.dumps({'task_state': task['status']}, ensure_ascii=True), flush=True)
            previous = task['status']
        if task['status'] not in {'queued', 'running', 'resume'}:
            return task
        time.sleep(3)
    record('task bounded completion', None, reason='poll_deadline', task_id=identifier, last_state=previous)
    return None


def authenticate():
    password = re.search(r'(?m)^密码\s*[：:]\s*(.+)$', (ROOT/'production-login.local.txt').read_text(encoding='utf-8-sig')).group(1).strip()
    login = call('POST', '/auth/login', json={'email': 'owner@agent.purelamp.uk', 'password': password})
    if not expect('production login', login, [201]):
        return False
    me = call('GET', '/users/me').json()
    SESSION.headers['x-organization-id'] = me['organizations'][0]['id']
    return True


def main():
    if not authenticate():
        return
    print(json.dumps({'audit_output': str(OUT)}), flush=True)
    random_id = str(uuid.uuid4())
    protected = ['/workbench/assets', '/workbench/tasks', '/workbench/data-plans/'+random_id,
                 '/datasets', '/datasets/'+random_id, '/datasets/'+random_id+'/governance', '/datasets/'+random_id+'/retention']
    for path in protected:
        expect('anonymous GET '+path.replace(random_id, ':id'), call('GET', BASE+path, external=True), [401, 403])
    for path in ['/workbench/capabilities', '/workbench/assets', '/workbench/tasks', '/datasets?limit=1']:
        expect('authorized GET '+path, call('GET', path), [200])
    for path in ['/datasets?limit=0', '/datasets?limit=51', '/datasets?cursor=bad', '/datasets?run_id=bad', '/datasets/not-a-uuid']:
        expect('invalid query '+path, call('GET', path), [400, 422])
    for path in ['/workbench/data-plans/'+random_id, '/datasets/'+random_id]:
        expect('nonexistent '+path.replace(random_id, ':id'), call('GET', path), [404])
    expect('missing upload file', call('POST', '/workbench/assets'), [400, 422])
    expect('missing upload ticket', call('POST', '/workbench/direct-upload', files={'file': ('synthetic.csv', b'x,y\n1,2\n')}), [400, 401, 403])
    expect('invalid download ticket', call('GET', '/workbench/direct-download?ticket=invalid'), [400, 401, 403])
    expect('invalid download artifact', call('POST', '/workbench/download-ticket', json={'artifactId':'bad'}), [400, 422])
    expect('invalid upload digest', call('POST', '/workbench/upload-ticket', json={'name':'audit.csv', 'size':10, 'digest':'bad'}), [400, 422])
    expect('invalid analysis request', call('POST', '/workbench/data-plans', json={}, headers={'Idempotency-Key':str(uuid.uuid4())}), [400, 422])
    files = [('one.csv', b'id,region,amount,date\n001,A,10.05,2026-09-01\n002,A,20.10,2026-09-02\n002,A,20.10,2026-09-02\n003,B,7.25,2026-09-03\nbad,C,oops,2026-09-04\n'),
             ('two.csv', b'id,region,amount,date\n004,B,1.50,2026-09-05\n')]
    for index, (name, content) in enumerate(files):
        filename = RUN+'-'+name
        (OUT/name).write_bytes(content)
        if index == 0:
            response = call('POST', '/workbench/assets', files={'file':(filename,content)})
        else:
            ticket = call('POST', '/workbench/upload-ticket', json={'name':filename,'size':len(content),'digest':hashlib.sha256(content).hexdigest()})
            if not expect('signed upload ticket', ticket, [200,201]):
                return
            t = ticket.json()
            response = call('POST', t['url'], external=True, headers={'Origin':ORIGIN,'x-upload-ticket':t['ticket']}, files={'file':(filename,content)})
        if not expect('synthetic upload '+name, response, [200,201]):
            return
        STATE['assets'].append(response.json()['id'])
        if index == 1:
            expect('signed upload replay rejected', call('POST', t['url'], external=True, headers={'Origin':ORIGIN,'x-upload-ticket':t['ticket']}, files={'file':(filename,content)}), [400,401,403,409])
    goal = '接口验收，仅合成数据。两表按上传顺序追加，id保留文本和前导零，以id去重保留第一条；amount转十进制金额，非法行隔离不能补0；date按YYYY-MM-DD解析；按region汇总amount之和，2位小数单位元，原生柱状图和Excel快照，保留明细、问题及对账。规则完整，无需可选风格追问。'
    payload = {'goal':goal,'kind':'analysis','assets':STATE['assets'],'outputs':['xlsx'],'timezone':'Asia/Shanghai'}
    expect('missing plan idempotency key', call('POST','/workbench/data-plans',json=payload), [400,422])
    key = str(uuid.uuid4())
    created = call('POST','/workbench/data-plans',json=payload,headers={'Idempotency-Key':key})
    if not expect('create actual analysis plan',created,[200,201,202]):
        return
    identifier = STATE['task_id'] = created.json()['id']
    same = call('POST','/workbench/data-plans',json=payload,headers={'Idempotency-Key':key})
    record('same request idempotence',same.ok and same.json().get('id')==identifier,status=same.status_code)
    expect('conflicting idempotence rejected',call('POST','/workbench/data-plans',json={**payload,'goal':goal+' changed'},headers={'Idempotency-Key':key}),[409])
    task = wait_task(identifier)
    if not task:
        return
    record('actual planning ready',task['status'] in {'waiting_confirmation','waiting_input'},status=task['status'])
    if task['status'] not in {'waiting_confirmation','waiting_input'}:
        (OUT/'synthetic-task-failed.json').write_text(json.dumps(task,ensure_ascii=False,indent=2),encoding='utf-8')
        return
    record('unconfirmed plan has no artifacts',not task.get('artifacts'))
    draft_r = call('GET','/workbench/data-plans/'+identifier)
    if not expect('GET analysis draft',draft_r,[200]):
        return
    draft = draft_r.json()
    (OUT/'model-draft.json').write_text(json.dumps(draft,ensure_ascii=False,indent=2),encoding='utf-8')
    old = {'revision':draft['revision'],'plan_hash':draft['plan_hash']}
    expect('wrong confirmation hash',call('POST',f'/workbench/data-plans/{identifier}/confirm',json={**old,'plan_hash':'0'*64}),[409])
    original = draft['plan']
    valid = (not original.get('questions') and [s['index'] for s in original['sources']]==[0,1]
             and original['group_by']==['region'] and any(o['op']=='dedupe' for o in original['operations']))
    record('real model plan follows required inputs', valid)
    if not valid:
        record('execution', None, reason='model_plan_requires_review_no_manual_substitution')
        return
    revised = copy.deepcopy(original)
    revised['title'] = '合成API验收 '+RUN
    revision_r = call('POST',f'/workbench/data-plans/{identifier}/revise',json={'revision':draft['revision'],'plan':revised})
    if not expect('revise actual plan title',revision_r,[200,201]):
        return
    revision = revision_r.json()
    expect('stale plan revision rejected',call('POST',f'/workbench/data-plans/{identifier}/revise',json={'revision':draft['revision'],'plan':revised}),[409])
    expect('stale confirmation rejected',call('POST',f'/workbench/data-plans/{identifier}/confirm',json=old),[409])
    confirmation={'revision':revision['revision'],'plan_hash':revision['plan_hash']}
    if not expect('confirm latest revision',call('POST',f'/workbench/data-plans/{identifier}/confirm',json=confirmation),[200,201,202]):
        return
    expect('repeat confirmation idempotent',call('POST',f'/workbench/data-plans/{identifier}/confirm',json=confirmation),[200,201,202])
    task=wait_task(identifier)
    if not task:
        return
    record('actual cleaning execution completed',task['status']=='completed',status=task['status'])
    (OUT/'synthetic-task.json').write_text(json.dumps(task,ensure_ascii=False,indent=2),encoding='utf-8')
    if task['status']!='completed':
        return
    artifacts=task['artifacts']
    record('four output artifacts',len(artifacts)==4,count=len(artifacts))
    for artifact in artifacts:
        received=call('GET','/workbench/artifacts/'+artifact['id'])
        good=received.ok and hashlib.sha256(received.content).hexdigest()==artifact['sha256']
        record('authenticated download '+artifact['name'],good,status=received.status_code)
        if good and Path(artifact['name']).name==artifact['name']:
            (OUT/artifact['name']).write_bytes(received.content)
    ticket=call('POST','/workbench/download-ticket',json={'artifactId':artifacts[0]['id']})
    if expect('signed download ticket',ticket,[200,201]):
        url=ticket.json()['url']
        downloaded=call('GET',url,external=True,headers={'Origin':ORIGIN})
        record('signed download hash',downloaded.ok and hashlib.sha256(downloaded.content).hexdigest()==artifacts[0]['sha256'],status=downloaded.status_code)
        expect('signed download replay rejected',call('GET',url,external=True,headers={'Origin':ORIGIN}),[400,401,403,409])
    machine=json.loads((OUT/'dataset.json').read_text(encoding='utf-8'))
    record('machine source IDs preserved',[r['id'] for r in machine['rows']]==['001','002','003','004'])
    calculated=hashlib.sha256(json.dumps(machine['rows'],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    record('v1 logical row hash verified',calculated==machine['content_hash'])
    metric=revised['metrics'][0]['label']
    table=task['result']['analysis']['table']
    record('independent business totals', {r['region']:float(r[metric]) for r in table}=={'A':30.15,'B':8.75})
    import openpyxl
    book=openpyxl.load_workbook(io.BytesIO((OUT/'report.xlsx').read_bytes()),data_only=False)
    record('Excel real native chart and leading zeros',len(book['图表']._charts)==1 and book['清洗明细']['A2'].value=='001')
    book.close()
    listing=call('GET','/datasets?run_id='+identifier)
    if not expect('filter new data version by source run',listing,[200]):
        return
    versions=listing.json()['items']
    if not record('one version registered',len(versions)==1,count=len(versions)):
        return
    version=STATE['version_id']=versions[0]['id']
    detail_r=call('GET','/datasets/'+version)
    if not expect('GET verified version',detail_r,[200]):
        return
    detail=detail_r.json()
    record('version hash verification',detail['verification']=='verified' and detail['dataset_ref']['logical_hash']==calculated)
    record('version detail does not expose raw rows','rows' not in detail and 'samples' not in detail)
    governance=call('GET',f'/datasets/{version}/governance')
    if expect('GET governance',governance,[200]):
        dictionary={'columns':[{'name':c['name'],'logical_dtype':c['logical_dtype'],'privacy':'internal','definition':'synthetic audit field'} for c in detail['schema']['columns']], 'allowed_purposes':['view','export_raw'],'expires_at':time.time()+30*86400}
        govrev=governance.json()['revision']
        invalid=copy.deepcopy(dictionary)
        invalid['columns'][0]['unknown']='reject'
        expect('unknown governance field rejected',call('POST',f'/datasets/{version}/governance',json={'expected_revision':govrev,'dictionary':invalid}),[400,422])
        past={**dictionary,'expires_at':time.time()-1}
        expect('past governance expiry rejected',call('POST',f'/datasets/{version}/governance',json={'expected_revision':govrev,'dictionary':past}),[400,409,422])
        published=call('POST',f'/datasets/{version}/governance',json={'expected_revision':govrev,'dictionary':dictionary})
        if expect('publish synthetic governance',published,[200,201]):
            expect('stale governance rejected',call('POST',f'/datasets/{version}/governance',json={'expected_revision':govrev,'dictionary':dictionary}),[409])
            reread=call('GET',f'/datasets/{version}/governance')
            record('governance exact persistence',reread.ok and reread.json()['dictionary']['expires_at']==dictionary['expires_at'] and reread.json()['revision']==govrev+1)
    retention=call('GET',f'/datasets/{version}/retention')
    if expect('GET retention',retention,[200]):
        rev=retention.json()['revision']
        policy={'remove_originals':False,'backup_scope':'external_pending'}
        written=call('POST',f'/datasets/{version}/retention',json={'expected_revision':rev,'policy':policy})
        if expect('publish nondestructive synthetic retention',written,[200,201]):
            expect('stale retention rejected',call('POST',f'/datasets/{version}/retention',json={'expected_revision':rev,'policy':policy}),[409])
    for path in ['/datasets/'+version,'/workbench/tasks/'+identifier]:
        expect('forged organization denied '+path.split('/')[1],call('GET',path,headers={'x-organization-id':str(uuid.uuid4())}),[403,404])


def supplement():
    """Finish the interface matrix using only this audit's registered synthetic IDs."""
    if not authenticate():
        return
    identifier, version = STATE['task_id'], STATE['version_id']
    missing = str(uuid.uuid4())
    for method, path in [('POST','/workbench/data-plans'), ('POST',f'/workbench/data-plans/{identifier}/revise'),
                         ('POST',f'/workbench/data-plans/{identifier}/confirm'),('POST','/workbench/assets'),
                         ('POST','/workbench/upload-ticket'),('POST','/workbench/download-ticket'),
                         ('POST','/workbench/tasks'),('POST',f'/workbench/tasks/{identifier}/cancel'),
                         ('GET','/workbench/artifacts/'+missing),('GET','/workbench/usage/2026-10'),
                         ('POST',f'/datasets/{version}/governance'),('POST',f'/datasets/{version}/retention')]:
        response = call(method, BASE+path, external=True, json={} if method=='POST' else None)
        expect('anonymous '+method+' '+path.replace(identifier,':task').replace(version,':version').replace(missing,':artifact'), response,[401,403])
    expect('GET usage current month',call('GET','/workbench/usage/2026-10'),[200])
    expect('POST tasks rejects malformed input',call('POST','/workbench/tasks',json={},headers={'Idempotency-Key':str(uuid.uuid4())}),[400,422])
    expect('missing cancellation task',call('POST',f'/workbench/tasks/{missing}/cancel'),[404])
    expect('completed task cancellation rejected',call('POST',f'/workbench/tasks/{identifier}/cancel'),[409])
    expect('confirmed plan cannot be revised',call('POST',f'/workbench/data-plans/{identifier}/revise',json={'revision':2,'plan':json.loads((OUT/'model-draft.json').read_text(encoding='utf-8'))['plan']}),[409])
    expect('revision schema rejects unknown fields',call('POST',f'/workbench/data-plans/{identifier}/revise',json={'revision':2,'plan':{},'unknown':True}),[400,422])
    expect('confirmation rejects unknown fields',call('POST',f'/workbench/data-plans/{identifier}/confirm',json={'revision':2,'plan_hash':'0'*64,'unknown':True}),[400,422])
    expect('nonexistent artifact',call('GET','/workbench/artifacts/'+missing),[404])
    first=call('GET','/datasets?limit=1').json()
    if first.get('next_cursor'):
        second=call('GET','/datasets?limit=1&cursor='+first['next_cursor'])
        record('pagination advances without duplication',second.ok and not ({x['id'] for x in first['items']} & {x['id'] for x in second.json()['items']}),status=second.status_code)
    else:
        record('pagination boundary',len(first['items'])<=1 and first.get('next_cursor') is None)
    own=call('GET','/datasets?run_id='+identifier).json()
    record('run filter excludes other versions',all(v['run_id']==identifier for v in own['items']) and any(v['id']==version for v in own['items']))
    response=call('GET',f'/datasets/{version}/governance')
    if response.ok:
        current=response.json()
        dictionary=current['dictionary']
        corrupt=copy.deepcopy(dictionary)
        corrupt['columns'][0]['name']='nonexistent_column'
        expect('dictionary structure mismatch rejected',call('POST',f'/datasets/{version}/governance',json={'expected_revision':current['revision'],'dictionary':corrupt}),[409])
        corrupt=copy.deepcopy(dictionary)
        corrupt['allowed_purposes']=['view','view']
        expect('duplicate governance purpose rejected',call('POST',f'/datasets/{version}/governance',json={'expected_revision':current['revision'],'dictionary':corrupt}),[400,422])
        payload={'expected_revision':current['revision'],'dictionary':dictionary}
        expect('forged organization governance denied',call('POST',f'/datasets/{version}/governance',json=payload,headers={'x-organization-id':str(uuid.uuid4())}),[403,404])
        no_export=copy.deepcopy(dictionary)
        no_export['allowed_purposes']=['view']
        changed=call('POST',f'/datasets/{version}/governance',json={'expected_revision':current['revision'],'dictionary':no_export})
        if expect('synthetic export permission removed',changed,[200,201]):
            artifact=json.loads((OUT/'synthetic-task.json').read_text(encoding='utf-8'))['artifacts'][0]
            try:
                expect('governed raw export denied',call('GET','/workbench/artifacts/'+artifact['id']),[403,409,410])
            finally:
                expect('synthetic export permission restored',call('POST',f'/datasets/{version}/governance',json={'expected_revision':changed.json()['revision'],'dictionary':dictionary}),[200,201])
    expect('POST retention route availability',call('POST',f'/datasets/{version}/retention',json={'expected_revision':0,'policy':{'remove_originals':False,'backup_scope':'external_pending'}}),[200,201,409])
    content=b'id,value\n001,1\n'
    ticket=call('POST','/workbench/upload-ticket',json={'name':RUN+'-mismatch.csv','size':len(content),'digest':hashlib.sha256(content).hexdigest()})
    if ticket.ok:
        t=ticket.json()
        expect('signed upload content mismatch rejected',call('POST',t['url'],external=True,headers={'Origin':ORIGIN,'x-upload-ticket':t['ticket']},files={'file':('audit.csv',b'wrong')}),[400,422])
    payload={'kind':'analysis','goal':'合成接口验收取消任务，请勿外发。仅使用所选测试数据。','assets':[STATE['assets'][0]],'outputs':['xlsx'],'timezone':'Asia/Shanghai'}
    cancelled=call('POST','/workbench/tasks',json=payload,headers={'Idempotency-Key':str(uuid.uuid4())})
    if expect('POST generic analysis task',cancelled,[200,201,202]):
        cancel_id=cancelled.json()['id']
        STATE['cancel_task_id']=cancel_id
        requested=call('POST',f'/workbench/tasks/{cancel_id}/cancel')
        if expect('cancel own synthetic analysis task',requested,[200,201]):
            end=time.monotonic()+90
            status=requested.json().get('status')
            while status in {'queued','running','resume','cancel_requested'} and time.monotonic()<end:
                time.sleep(2)
                status=call('GET','/workbench/tasks/'+cancel_id).json()['status']
            record('synthetic cancellation terminal',status=='cancelled',status=status)
            expect('cancelled analysis cannot be confirmed',call('POST',f'/workbench/data-plans/{cancel_id}/confirm',json={'revision':1,'plan_hash':'0'*64}),[403,404,409])


def purpose_probe():
    """Reproduce governance enforcement gaps only on this run's disposable data."""
    if not authenticate():
        return
    version=STATE['version_id']
    task=json.loads((OUT/'synthetic-task.json').read_text(encoding='utf-8'))
    current=call('GET',f'/datasets/{version}/governance').json()
    original=current['dictionary']
    restricted=copy.deepcopy(original)
    restricted['allowed_purposes']=['view']
    changed=call('POST',f'/datasets/{version}/governance',json={'expected_revision':current['revision'],'dictionary':restricted})
    if not expect('reproduce export restriction on synthetic version',changed,[200,201]):
        return
    revision=changed.json()['revision']
    try:
        for name in ['dataset.json','cleaned.csv']:
            artifact=next(a for a in task['artifacts'] if a['name']==name)
            response=call('GET','/workbench/artifacts/'+artifact['id'])
            record('export_raw enforcement '+name,response.status_code in (403,409,410),status=response.status_code,returned_original_hash=response.ok and hashlib.sha256(response.content).hexdigest()==artifact['sha256'])
            if name=='dataset.json':
                ticket=call('POST','/workbench/download-ticket',json={'artifactId':artifact['id']})
                if ticket.ok:
                    response=call('GET',ticket.json()['url'],external=True,headers={'Origin':ORIGIN})
                    record('export_raw enforcement signed direct download',response.status_code in (403,409,410),status=response.status_code,returned_original_hash=response.ok and hashlib.sha256(response.content).hexdigest()==artifact['sha256'])
        hidden=copy.deepcopy(original)
        hidden['allowed_purposes']=['export_raw']
        no_view=call('POST',f'/datasets/{version}/governance',json={'expected_revision':revision,'dictionary':hidden})
        if expect('restrict synthetic view purpose',no_view,[200,201]):
            revision=no_view.json()['revision']
            response=call('GET',f'/datasets/{version}')
            body=response.json()
            record('view enforcement version profile',response.status_code in (403,409,410) or (response.ok and body.get('verification')=='blocked' and body.get('schema') is None and body.get('profile') is None),status=response.status_code,verification=body.get('verification'))
            response=call('GET','/workbench/tasks/'+STATE['task_id'])
            record('view enforcement source task result',response.status_code in (403,409,410),status=response.status_code)
    finally:
        restored=call('POST',f'/datasets/{version}/governance',json={'expected_revision':revision,'dictionary':original})
        expect('restore exact synthetic governance after probes',restored,[200,201])
        readback=call('GET',f'/datasets/{version}/governance')
        record('restored governance verified',readback.ok and readback.json()['dictionary']==original)


if __name__=='__main__':
    try:
        if len(sys.argv)==3 and sys.argv[1] in {'--supplement','--purpose-probe'}:
            existing=Path(sys.argv[2]).resolve()
            if not existing.is_relative_to(ROOT/'.test-runs'):
                raise ValueError('audit_directory_outside_test_runs')
            saved=json.loads((existing/'results.json').read_text(encoding='utf-8'))
            OUT, STATE, RESULTS=existing,saved['state'],saved['checks']
            if sys.argv[1]=='--supplement':
                supplement()
            else:
                purpose_probe()
        else:
            main()
    except requests.RequestException as error:
        record('network outcome',None,error_type=type(error).__name__,note='POST not automatically retried; inspect saved task state')
    except Exception as error:
        record('audit harness or product contract',False,error_type=type(error).__name__)
        raise
    finally:
        print(json.dumps({'output':str(OUT),'pass':sum(r['result']=='PASS' for r in RESULTS),'fail':sum(r['result']=='FAIL' for r in RESULTS),'blocked':sum(r['result']=='BLOCKED' for r in RESULTS)}),flush=True)
        SESSION.close()
    if any(r['result']=='FAIL' for r in RESULTS):
        raise SystemExit(1)
    if any(r['result']=='BLOCKED' for r in RESULTS):
        raise SystemExit(2)
