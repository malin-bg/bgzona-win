"""Build the admitted PUBLIC snapshot with PROD source, acceptance and seal."""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import unquote, urlsplit

import acceptance
import build
import delivery
from artifact_seal import require, seal, verify
from media_support import atomic, data, fhash

LAB = 'malin-bg/bgzona-github-lab'
DEV = 'malin-bg/bgzona-win-dev'
PROD = 'malin-bg/bgzona-win'
PUBLIC_REF = 'refs/heads/publisher-data'
PUBLIC_ROOT = '05cfdeb41ca116dc07614906fbbdee9b3a597745'
READER = '0fb422f380fa3bbe42543fc474a0b8466b4e228e'
OWNER = 252877943
APP = 353092585
OID = r'[a-f0-9]{40}'
SID = r'[a-f0-9]{64}'
RUN = r'[1-9][0-9]{0,15}'
PROOF = r'real-dev-[a-f0-9]{32}-(' + OID + ')-(' + SID + ')-' + SID
INPUT = r'rs4n-prod:(' + RUN + '):(' + RUN + '):(' + OID + ')'


def api(repo, path):
    return json.loads(delivery.get('https://api.github.com/repos/' + repo + path, 2_000_000))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def public_version(host, sid=None):
    opener = build_opener(NoRedirect)
    url = f'https://{host}/media-version.json' + (f'?cid={sid}' if sid else '')
    with opener.open(Request(url, headers={'Cache-Control': 'no-cache',
                                          'User-Agent': 'BGZONA-PROD/1'}), timeout=15) as response:
        require(response.status == 200, 'VERSION_HTTP')
        raw = response.read(8193)
        require(len(raw) <= 8192, 'VERSION_SIZE')
        return json.loads(raw)


def current_public(commit):
    ref = api(LAB, '/git/ref/heads/publisher-data')
    require(ref['ref'] == PUBLIC_REF and ref['object']['type'] == 'commit'
            and ref['object']['sha'] == commit, 'PUBLIC_HEAD_MOVED')


def require_jobs(repo, run, names):
    page = api(repo, f'/actions/runs/{run}/attempts/1/jobs?per_page=100')
    rows = page['jobs']
    require(page['total_count'] == len(rows) == len({job['name'] for job in rows}),
            'RUN_JOBS_INCOMPLETE')
    outcomes = {job['name']: job['conclusion'] for job in rows}
    require(all(outcomes.get(name) == 'success' for name in names), 'REQUIRED_JOB_FAILED')


def prove(lab_run, dev_run, commit, sid):
    current_public(commit)
    deadline = time.monotonic() + 600
    while True:
        lab = api(LAB, '/actions/runs/' + lab_run)
        dev = api(DEV, '/actions/runs/' + dev_run)
        for run, repo, repo_id, workflow, branch, actor, title, key in (
            (lab, LAB, 1426765395, 408732936, 'automation-control', OWNER, 'BGZONA B real', lab_run),
            (dev, DEV, 1149689018, 232539432, 'main', APP, 'DEV automatic real publication', dev_run),
        ):
            require(run['id'] == int(key) and run['workflow_id'] == workflow and run['head_branch'] == branch
                    and run['event'] == 'workflow_dispatch' and run['run_attempt'] == 1
                    and run['actor']['id'] == run['triggering_actor']['id'] == actor
                    
                    and run['display_title'] == title
                    and all(run[k]['id'] == repo_id and run[k]['full_name'] == repo
                            for k in ('repository', 'head_repository')), 'UPSTREAM_RUN_IDENTITY')
        for run in (lab, dev):
            if run['status'] == 'completed':
                require(run['conclusion'] == 'success', 'UPSTREAM_RUN_FAILED')
            else:
                require(run['status'] in ('queued', 'requested', 'waiting', 'pending', 'in_progress'),
                        'UPSTREAM_RUN_STATUS')
        if lab['status'] == dev['status'] == 'completed':
            break
        current_public(commit)
        require(time.monotonic() < deadline, 'UPSTREAM_RUN_TIMEOUT')
        time.sleep(12)
    require_jobs(LAB, lab_run, ('h1-export', 'h1-write', 'h1-consumer', 'h1-dispatch-dev'))
    require_jobs(DEV, dev_run, ('Read-only PUBLIC snapshot DEV acceptance',
                               'Deploy only the admitted real PUBLIC snapshot to DEV'))
    page = api(LAB, f'/actions/runs/{lab_run}/artifacts?per_page=100')
    rows = page['artifacts']
    require(page['total_count'] == len(rows), 'LAB_ARTIFACTS_INCOMPLETE')
    proofs = [r for r in rows if r['name'].startswith('real-dev-')]
    admissions = [r for r in rows if r['name'].startswith('dev-admitted-')]
    require(len(proofs) == len(admissions) == 1, 'LAB_ARTIFACT_BINDING')
    proof = re.fullmatch(PROOF, proofs[0]['name'])
    require(proof and proof.groups() == (commit, sid)
            and admissions[0]['name'] == 'dev-admitted-' + dev_run, 'LAB_PROOF_BINDING')
    for row in proofs + admissions:
        require(not row['expired'] and re.fullmatch('sha256:' + SID, row['digest'])
                and row['workflow_run']['id'] == int(lab_run)
                and row['workflow_run']['head_sha'] == lab['head_sha'], 'LAB_ARTIFACT_PROVENANCE')
    expected = {'schema': 1, 'channel': 'dev', 'data_revision': commit, 'snapshot': sid}
    deadline = time.monotonic() + 60
    while public_version('dev.bgzona.win', sid) != expected:
        require(time.monotonic() < deadline, 'LIVE_DEV_SNAPSHOT')
        time.sleep(5)
    return {'channel': 'prod', 'cid': sid, 'snapshot': sid, 'data_revision': commit,
            'lab_run': lab_run, 'dev_run': dev_run}


def published():
    version = public_version('bgzona.win')
    require(version['channel'] == 'prod', 'PROD_VERSION_CHANNEL')
    if 'data_revision' not in version:
        require(set(version) == {'channel', 'cid', 'registry_sha256'}
                and re.fullmatch(SID, version['cid'])
                and re.fullmatch(SID, version['registry_sha256']), 'PROD_LEGACY_VERSION')
        return None
    require(set(version) == {'channel', 'cid', 'snapshot', 'data_revision', 'lab_run', 'dev_run'}
            and re.fullmatch(OID, version['data_revision']) and re.fullmatch(SID, version['snapshot'])
            and version['cid'] == version['snapshot']
            and all(re.fullmatch(RUN, version[key]) for key in ('lab_run', 'dev_run')), 'PROD_REAL_VERSION')
    return version


def select():
    if os.environ['GITHUB_EVENT_NAME'] == 'push':
        version = published()
        event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())
        if (event['before'] == 'a05cf85b1b7563665cd8a84354fa9fc9d39e9b58'
                and event['head_commit']['message'] == 'Recover admitted PROD snapshot 537929b4'):
            require(version is not None and version['cid'] ==
                    '80b4c8e87a4d77a546458c98dde92102c7b380109580a94bf9b91b944cf26f18', 'RECOVERY_PREVIOUS_PROD')
            return prove('46142617428', '46142777701',
                         '4d8d0e2ad322ff89c3345d8fe3e2ee7b13895823',
                         '537929b414252a4e866321b8ffdd821f370cf592400a46ed93e30f178019fd85')
        if version is not None:
            current_public(version['data_revision'])
        return version
    values = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_bytes())['inputs']
    marker = values['input_trust']
    require(isinstance(marker, str), 'INPUT_TRUST_TYPE')
    if not marker.startswith('rs4n-prod:'):
        return None
    request = re.fullmatch(INPUT, marker)
    require(request and re.fullmatch(SID, values['accepted_cid'])
            and values.get('verify_only', 'false') == 'false'
            and not values.get('published_source') and not values.get('published_run'), 'PROD_INPUT')
    return prove(*request.groups(), values['accepted_cid'])


def render(site, reader, repository, work, hugo, version):
    """Use the same trusted Git projection as DEV and the existing PROD renderer."""
    workspace = Path(os.path.commonpath((site, reader, repository, work)))
    require(workspace != Path(workspace.anchor) and work.parent.is_dir() and not work.exists()
            and not work.is_relative_to(site), 'NEW_ISOLATED_OUTPUT_REQUIRED')
    sys.path.insert(0, str(reader / 'tools/media_snapshot/git_snapshot'))
    import site_input
    package = Path(site_input.__file__).resolve().parent

    def rel(path):
        return os.path.relpath(path, package).replace(os.sep, '/')

    config = {'schema': 1, 'channel': 'prod', 'endpoint': rel(repository),
              'workspace': rel(workspace), 'output_workspace': rel(work.parent),
              'ref': PUBLIC_REF, 'root': PUBLIC_ROOT}
    atomic(package / 'site-input-policy.json', data(config))
    candidate = work / 'candidate'
    candidate.mkdir(parents=True)
    binding = {'data_commit': version['data_revision'], 'snapshot': version['snapshot'],
               'selection': 'CURRENT'}
    manifest, states = site_input.materialize(None, binding, candidate / 'media')
    atomic(candidate / 'validated-manifest.json', data(manifest))
    command, result = build.render(site, candidate, hugo)
    require(result.returncode == 0, 'PROD_HUGO_BUILD')
    atomic(candidate / 'build-receipt.json', data({'states': states, 'published': len(manifest['items']), 'command': command}))
    atomic(work / 'baseline.toml', ('resourceDir = ' + json.dumps((work / 'baseline-resources').as_posix()) + '\n').encode())
    delivery.run([hugo, '--source', str(site), '--config', str(site / 'hugo.toml') + ',' + str(work / 'baseline.toml'),
                  '--destination', str(work / 'baseline'), '--cacheDir', str(work / 'baseline-cache'),
                  '--baseURL', delivery.BASE, '--environment', 'production', '--noBuildLock'], work / 'baseline.log')
    report = acceptance.validate(candidate, work / 'baseline', work / 'acceptance.json')
    require(report['status'] == 'PASS', 'PROD_ACCEPTANCE')
    public = candidate / 'public'
    version_path = public / 'media-version.json'
    require(not version_path.exists(), 'PROD_VERSION_PATH')
    atomic(version_path, data(version))
    tree = seal(public, work / 'site-seal.json')
    verify(public, work / 'site-seal.json', tree)
    atomic(work / 'site-tree.sha256', (tree + '\n').encode('ascii'))
    pairs = {}
    paths = {'/media-version.json', '/', '/kolaji/', '/poslaniya/'}
    for row in report['pages'].values():
        for field in ('url', 'full', 'og'):
            url = urlsplit(row[field])
            require(url.netloc in ('', 'bgzona.win'), 'PROD_CHECK_ORIGIN')
            paths.add(url.path)
    for rel in sorted(paths):
        name = unquote(rel.lstrip('/')) + ('index.html' if rel.endswith('/') else '')
        file = public / name
        require(file.is_relative_to(public) and file.stat().st_size <= 16_000_000, 'PROD_CHECK_FILE')
        pairs[rel] = fhash(file)
    print('PROD_SNAPSHOT_ACCEPTANCE_PASS', version['snapshot'], len(report['pages']), tree)
    return pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=('select', 'build', 'recheck'))
    parser.add_argument('--work', type=Path)
    parser.add_argument('--version', required=True, type=Path)
    parser.add_argument('--hugo')
    args = parser.parse_args()
    site = Path.cwd().resolve()
    if args.stage == 'select':
        version = select()
        if version is not None:
            atomic(args.version, data(version))
            with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='ascii') as stream:
                stream.write('real=true\n')
        elif os.environ.get('VERIFY_ONLY') != 'true':
            require(published() is None, 'LEGACY_PROD_ROLLBACK_REFUSED')
    else:
        version = json.loads(args.version.read_bytes())
        current_public(version['data_revision'])
        if args.stage == 'build':
            reader = site / '.bgz-snapshot-code'
            def head(path, *command):
                return subprocess.check_output(['git', '-C', str(path), *command], text=True).splitlines()
            require(head(reader, 'rev-parse', 'HEAD') == [READER]
                    and head(reader, 'remote', 'get-url', 'origin') == ['https://github.com/' + DEV],
                    'DEV_READER_PIN')
            checkout = site / '.bgz-public'
            require(head(checkout, 'rev-parse', 'HEAD', PUBLIC_REF) == [version['data_revision']] * 2
                    and head(checkout, 'rev-list', '--max-parents=0', 'HEAD') == [PUBLIC_ROOT]
                    and head(checkout, 'remote', 'get-url', 'origin') == ['https://github.com/' + LAB],
                    'PUBLIC_CHECKOUT')
            pairs = render(site, reader, checkout / '.git', args.work.resolve(), args.hugo, version)
            wire = json.dumps(list(pairs.items()), separators=(',', ':'), ensure_ascii=True)
            require(len(wire) <= 64000, 'PROD_CHECKS_LIMIT')
            with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='ascii') as stream:
                stream.write('cid=' + version['cid'] + '\nchecks=' + wire + '\ndata_revision=' + version['data_revision'] + '\n')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        message = str(error)
        code = message if re.fullmatch(r'[A-Z][A-Z0-9_]+', message) else type(error).__name__
        raise SystemExit('PROD_SNAPSHOT_STOP:' + code) from None
