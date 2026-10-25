"""Narrow code-only guard rollout over pinned live images. No schema, worker or key changes."""
import argparse
import hashlib
import json
import runpy
import shlex
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONNECT = runpy.run_path(str(ROOT/'scripts/production-tools.py'))['connect']
FILES = ['app/workbench/api.py', 'app/workbench/data/datasets.py',
         'app/workbench/data/governance.py', 'app/workbench/data/retention.py']


def command(client, text, timeout=180):
    _, out, err = client.exec_command(text, timeout=timeout)
    output = out.read().decode(errors='replace')
    error = err.read().decode(errors='replace')
    if out.channel.recv_exit_status():
        raise RuntimeError(output + error)
    return output.strip()


def metadata(client, container):
    fields = '{{json .Image}} {{json .Config.WorkingDir}} {{json .Config.Labels}}'
    raw = command(client, 'docker inspect '+shlex.quote(container)+' --format '+shlex.quote(fields))
    decoder = json.JSONDecoder()
    values = []
    while raw.strip():
        item, end = decoder.raw_decode(raw.lstrip())
        values.append(item)
        raw = raw.lstrip()[end:]
    image, working, labels = values
    paths = labels['com.docker.compose.project.config_files'].split(',')
    if not all(path.startswith('/opt/agent-workbench/releases/') for path in paths):
        raise ValueError('unexpected_compose_source')
    return {'container':container, 'image':image, 'working':working, 'compose':paths}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['prepare','publish'])
    parser.add_argument('--directory', required=True)
    parser.add_argument('--api-build')
    args = parser.parse_args()
    directory = Path(args.directory).resolve()
    if not directory.is_relative_to(ROOT/'data'):
        raise ValueError('private_evidence_directory_required')
    with CONNECT() as client:
        if args.action == 'prepare':
            directory.mkdir(parents=True, exist_ok=False)
            build = Path(args.api_build).resolve()
            if not build.is_relative_to(ROOT/'.test-runs') or not build.name.startswith('ml-api-build-'):
                raise ValueError('verified_isolated_api_build_required')
            javascript = build/'dist/modules/agents/agents.service.js'
            if not javascript.is_file():
                raise ValueError('missing_built_agent_service')
            execution = metadata(client,'agent-workbench-execution-api-1')
            console = metadata(client,'agent-workbench-console-api-1')
            name = directory.name
            remote = '/opt/agent-workbench/releases/'+name
            archive = directory/'patch.tgz'
            with tarfile.open(archive,'w:gz') as tar:
                for path in FILES:
                    tar.add(ROOT/path,arcname='execution/'+path)
                tar.add(javascript,arcname='console/agents.service.js')
            digest = hashlib.sha256(archive.read_bytes()).hexdigest()
            manifest = {'remote':remote, 'digest':digest, 'execution':execution, 'console':console,
                        'execution_image':'agent-workbench-execution-api:'+name,
                        'console_image':'agent-workbench-console-api:'+name}
            (directory/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
            command(client,'mkdir '+shlex.quote(remote))
            with client.open_sftp() as sftp:
                sftp.put(str(archive),remote+'/patch.tgz')
                for service in ['execution','console']:
                    base='agent-workbench-'+service+'-base:'+name
                    content='FROM '+base+'\n'
                    content += 'COPY execution/app/ /app/app/\n' if service=='execution' else 'COPY console/agents.service.js '+console['working']+'/dist/modules/agents/agents.service.js\n'
                    with sftp.open(remote+'/Dockerfile.'+service,'w') as stream:
                        stream.write(content)
                    command(client,'docker tag '+shlex.quote(manifest[service]['image'])+' '+shlex.quote(base))
            command(client,'cd '+shlex.quote(remote)+' && test "$(sha256sum patch.tgz | cut -d\' \' -f1)" = '+shlex.quote(digest)+' && tar -xzf patch.tgz')
            for service in ['execution','console']:
                print(command(client,'cd '+shlex.quote(remote)+' && docker build --network none --pull=false -f Dockerfile.'+service+' -t '+shlex.quote(manifest[service+'_image'])+' .',timeout=300),flush=True)
            print(command(client,'docker run --rm --network none --read-only --tmpfs /tmp:rw,size=64m --entrypoint python '+shlex.quote(manifest['execution_image'])+' -B -c '+shlex.quote('import app.workbench.api; import app.workbench.data.datasets; import app.workbench.data.governance; import app.workbench.data.retention; print("Pinned guard image imports passed")')),flush=True)
            (directory/'prepared.sha256').write_text(digest,encoding='ascii')
            print(json.dumps({'prepared':str(directory),'schema_changes':False,'workers_changed':False}),flush=True)
        else:
            manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
            if (directory/'prepared.sha256').read_text() != manifest['digest']:
                raise ValueError('unqualified_patch')
            for service in ['execution','console']:
                live = metadata(client,manifest[service]['container'])
                if live['image'] != manifest[service]['image']:
                    raise ValueError('live_image_changed_since_prepare')
            remote = manifest['remote']
            def apply(service, rollback=False):
                config=manifest[service]
                target='execution-api' if service=='execution' else 'console-api'
                image=config['image'] if rollback else manifest[service+'_image']
                path=remote+'/'+service+('-rollback' if rollback else '-publish')+'.yaml'
                with client.open_sftp() as sftp:
                    with sftp.open(path,'w') as stream:
                        stream.write('services:\n  '+target+':\n    image: '+image+'\n')
                flags=' '.join('-f '+shlex.quote(p) for p in config['compose']+[path])
                text='docker compose --project-name agent-workbench --env-file /opt/agent-workbench/shared/.env.production '+flags+' up -d --no-deps --no-build '+target
                print(command(client,text,timeout=180),flush=True)
                check='docker inspect '+shlex.quote(config['container'])+' --format '+shlex.quote('{{.State.Running}}')
                if command(client,check) != 'true':
                    raise RuntimeError('replacement_container_not_running')
            try:
                apply('execution')
                apply('console')
            except Exception:
                apply('execution',rollback=True)
                apply('console',rollback=True)
                raise
            print(json.dumps({'published':manifest['remote'],'schema_changes':False,'workers_changed':False,'rollback_manifest':str(directory/'manifest.json')}),flush=True)


if __name__=='__main__':
    main()
