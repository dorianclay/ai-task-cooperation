"""Linux Docker grader: no host mounts, network, credentials or elevated capabilities."""
import json, os, secrets, shutil, subprocess
from pathlib import Path
import lcb
from openrouter_replication.openrouter_v7 import atomic, digest

class Grader:
    def __init__(self, cache, image='python:3.12-slim'):
        self.cache = Path(cache); self.cache.mkdir(parents=True, exist_ok=True)
        if not shutil.which('docker'):
            raise RuntimeError('Docker required; refusing unsandboxed execution')
        info = subprocess.run(['docker','image','inspect',image], check=True, capture_output=True, text=True)
        self.image = json.loads(info.stdout)[0]['Id']

    def command(self, name, script):
        return ['docker','run','--rm','--name',name,'--network=none','--read-only',
            '--cap-drop=ALL','--security-opt=no-new-privileges','--user=65534:65534',
            '--pids-limit=32','--memory=256m','--memory-swap=256m','--cpus=1',
            '--ulimit','cpu=600:600','--ulimit','nofile=64:64',
            '--tmpfs','/tmp:rw,noexec,nosuid,size=16m','-i',self.image,'python','-I','-c',script]

    def __call__(self, code, ticket):
        key = digest({'code':code,'ticket':ticket,'runner':lcb._RUNNER,'image':self.image})
        path = self.cache / (key + '.json')
        if path.exists():
            return json.loads(path.read_text())['passed']
        token = secrets.token_hex(16)
        payload = json.dumps(dict(code=str(code),func=ticket['func'],tests=ticket['tests'],token=token,per_test=lcb.PER_TEST_SECONDS))
        name = 'qwen-v7-' + secrets.token_hex(8)
        try:
            r = subprocess.run(self.command(name,lcb._RUNNER),input=payload,
                capture_output=True,text=True,timeout=lcb.TOTAL_SECONDS)
            if r.returncode in (125,126,127):
                raise RuntimeError('Docker infrastructure error: '+r.stderr[:200])
            passed = r.returncode == 0 and r.stdout.endswith('\n'+token)
            status = r.returncode
        except subprocess.TimeoutExpired:
            subprocess.run(['docker','rm','-f',name],capture_output=True)
            passed, status = False, 'timeout'
        atomic(path,{'passed':passed,'exit_status':status,'ticket':ticket['id'],'image':self.image})
        return passed

    def validate(self):
        probe = '''import os, socket
assert 'OPENROUTER_API_KEY' not in os.environ
assert not os.path.exists('/github/workspace')
try:
    open('/escape','w').write('bad')
except OSError:
    pass
else:
    raise AssertionError('writable root')
s = socket.socket(); s.settimeout(1)
try:
    s.connect(('1.1.1.1',443))
except OSError:
    pass
else:
    raise AssertionError('network available')
print('ISOLATION_OK')
'''
        r = subprocess.run(self.command('incentives-check-'+secrets.token_hex(4),probe),input='',capture_output=True,text=True,timeout=20)
        if r.returncode or 'ISOLATION_OK' not in r.stdout:
            raise RuntimeError('Container isolation self-check failed')
        ticket = {'id':'validation/add','func':'add','tests':[['2\n3','5']]}
        assert self('class Solution:\n def add(self,a,b): return a+b',ticket)
        assert not self('class Solution:\n def add(self,a,b): return 0',ticket)
