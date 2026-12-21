"""Offline local defaults through real helpers, launchers, runners and catalog assembly."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from unittest.mock import patch

from test_install_endpoints import FACTORY, ROOT, private_doc, stage_helper
from test_model_catalog_generation import NATIVE, module as catalog, stage_cards

MODEL = 'hf:owner/model/x.gguf'
OTHER = 'hf:owner/other/y.gguf'

# Each endpoint helper (including concurrent callers) sees its own sequence.
SNAPSHOT_READER = '''import json,os,sys
from pathlib import Path
home = Path.home()
def read_snapshot(field, path):
 steps = home/'snapshots'
 if not steps.exists():
  return path.read_text()
 trace = home/('trace-' + str(os.getppid()))
 with trace.open('a') as log: print(field, file=log)
 index = trace.read_text().splitlines().count(field) - 1
 values = json.loads(steps.read_text())
 return json.dumps(values[min(index,len(values)-1)][field])
'''


def installed(key, state='Unloaded', acquisition='Installed'):
    return dict(modelId=key, acquisitionState=dict(_tag=acquisition, residencyState=dict(_tag=state)))


def serving(key, tag):
    return installed(key) | dict(servingState=dict(_tag=tag))


def metadata(key=MODEL, context=262144, efforts=('none', 'low', 'high', 'max')):
    return dict(id=key, context_length=context, architecture=dict(input_modalities=['text', 'image']),
                supported_parameters=['tools', 'reasoning', 'reasoning_effort'],
                reasoning=dict(supported_efforts=efforts, default_effort='high'),
                top_provider=dict(context_length=context, max_completion_tokens=32768))


class LocalMagnitudeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.bins = self.home / 'bin'
        stage_helper(self.bins)
        # Never consult the workstation's listener, even on a failed fake curl.
        self.module = self.bins / 'local_magnitude.py'
        with self.module.open('a') as module:
            module.write("""
def fixture_connection(address, timeout):
    assert address == ("127.0.0.1", 10100) and timeout > 0
    home = Path.home()
    if (home/'denied').exists():
        raise PermissionError
    if (home/'absent').exists():
        raise ConnectionRefusedError
    return open(os.devnull)
socket.create_connection = fixture_connection
real_probe = run_probe
def fixture_probe(command, **kwargs):
    if command[0] == "/bin/ps":
        assert command[1:] == ["-p", command[2], "-o", "lstart="] and command[2].isdigit()
        if (Path.home()/'no-ps').exists():
            raise PermissionError
        return 0, b"Mon Dec 21 09:00:00 2026"
    return real_probe(command, **kwargs)
run_probe = fixture_probe
""")
        stage_cards(self.home / '.codex')
        (self.home / '.codex/config.toml').write_text(
            (ROOT / 'codex-agent/model-providers.toml').read_text())
        self.source = self.home / '.codex/model-catalogs/local.json'
        self.source.parent.mkdir()
        self.stage_catalog(NATIVE)
        self.metadata = self.home / 'metadata'
        self.inventory = self.home / 'inventory'
        self.serve([metadata()], [installed(MODEL)])
        self.capture = self.home / 'capture.json'
        self.health = self.home / 'health.txt'
        self.env = dict(HOME=str(self.home), PATH=str(self.bins)+':'+os.environ['PATH'],
                        TMPDIR=str(self.home), CAPTURE=str(self.capture),
                        AGENT_TOOLS_FILE=str(ROOT / 'scripts/agent-tools.zsh'))
        self.write_stub('curl', SNAPSHOT_READER + """
url=sys.argv[-1]
if url.endswith('/models'):
 assert '--write-out' in sys.argv and '-L' not in sys.argv
 (home/'requested').write_text(url)
 print(read_snapshot('api', home/'metadata')+'200',end='')
else:
 with (home/'health.txt').open('a') as f: f.write(url+'\\n')
 if (home/'absent').exists(): sys.exit(7)
 if (home/'slow').exists():
  (home/'slow').unlink()
  sys.exit(28)
 response=home/'response'
 if response.exists():
  print(response.read_text(),end='')
  if (home/'initializing').exists(): response.unlink()
  if (home/'disappear').exists(): (home/'absent').touch()
 else:
  print('{"service":"magnitude-acn","state":{"_tag":"Ready"}}200',end='')
""")
        self.cli = self.home/'.magnitude/bin/magnitude'
        self.cli.parent.mkdir(parents=True)
        self.write_stub(self.cli, SNAPSHOT_READER + """
assert sys.argv[1:]==['models','list','--json']
assert 'ANTHROPIC_AUTH_TOKEN' not in os.environ
print(read_snapshot('cli', home/'inventory'))
""")
        for runtime in ('claude', 'codex'):
            self.write_stub(runtime, '''import json,os,sys,tomllib
from pathlib import Path
args=sys.argv[1:]
value={'argv':args}
if '--settings' in args:
 value['settings']=json.loads(args[args.index('--settings')+1])
 value['auth']=os.environ.get('ANTHROPIC_AUTH_TOKEN')
 value['inherited']={k:os.environ[k] for k in ('CLAUDE_CODE_EFFORT_LEVEL','MAX_THINKING_TOKENS') if k in os.environ}
else:
 home=Path(os.environ['CODEX_HOME'])
 value['card']=tomllib.loads((home/'local.config.toml').read_text())
 value['base']=tomllib.loads((home/'config.toml').read_text())
 for i, arg in enumerate(args):
  if arg=='-c': value['card'].update(tomllib.loads(args[i+1]))
Path(os.environ['CAPTURE']).write_text(json.dumps(value))
''')

    def stage_catalog(self, native):
        with patch.object(catalog, 'CATALOG_DIR', self.source.parent):
            output = catalog.assemble(native, 'local', self.home / '.codex')
        self.source.write_text(json.dumps(output))

    def serve(self, models, states):
        self.metadata.write_text(json.dumps(dict(object='list', data=models)))
        self.inventory.write_text(json.dumps(dict(models=states)))

    def discovery_sequence(self, snapshots):
        (self.home/'snapshots').write_text(json.dumps(snapshots))

    def write_stub(self, name, body):
        path = self.bins / name
        path.write_text('#!'+sys.executable+'\n'+body)
        path.chmod(0o755)

    def clear_markers(self):
        self.capture.unlink(missing_ok=True)
        self.health.unlink(missing_ok=True)

    def run_shell(self, command, *args):
        return subprocess.run(['zsh', '-f', '-c', 'source "$1"; '+command, '_',
                               self.env['AGENT_TOOLS_FILE'], *args],
                              env=self.env, capture_output=True, text=True, timeout=12)

    def cold_service(self):
        (self.home/'absent').touch()
        self.starts = self.home/'starts'
        self.write_stub(self.cli, SNAPSHOT_READER + r'''import time
if sys.argv[1:] == ['serve']:
 def opened(fd):
  try: os.fstat(fd)
  except OSError: return False
  return True
 snapshot=dict(cwd=os.getcwd(), session=os.getsid(0)==os.getpid(), env=dict(os.environ),
               fds=[fd for fd in range(3,256) if opened(fd)],
               streams=[os.path.samestat(os.fstat(i),os.stat(os.devnull)) for i in range(3)])
 with (home/'starts').open('a') as log: print(json.dumps(snapshot),file=log)
 deadline=time.monotonic()+10
 while (home/'hold').exists() and time.monotonic()<deadline: time.sleep(0.02)
 if (home/'fail').exists(): sys.exit(23)
 (home/'absent').unlink(missing_ok=True)
 while not (home/'finish').exists() and time.monotonic()<deadline: time.sleep(0.02)
 (home/'finished').touch()
else:
 assert sys.argv[1:] == ['models','list','--json'] and not (home/'absent').exists()
 print(read_snapshot('cli', home/'inventory'))
''')
        def finish():
            (self.home/'finish').touch()
            (self.home/'hold').unlink(missing_ok=True)
            if self.starts.exists() and not (self.home/'fail').exists():
                self.wait_for(lambda: (self.home/'finished').exists())
        self.addCleanup(finish)

    def wait_for(self, condition):
        deadline = time.monotonic() + 5
        while not condition():
            if time.monotonic() >= deadline:
                self.fail('timed out waiting for fake Magnitude')
            time.sleep(0.02)

    def hold_until_contention(self):
        with self.module.open('a') as module:
            module.write("""
real_flock = fcntl.flock
def observe_flock(fd, mode):
    try:
        real_flock(fd, mode)
    except BlockingIOError:
        (Path.home()/'contended').touch()
        raise
fcntl.flock = observe_flock
""")
        (self.home/'hold').touch()

    def test_cold_start_concurrent_runners_detach_and_reuse(self):
        self.cold_service()
        self.hold_until_contention()
        assessing = serving(MODEL, 'Assessing')
        assessed = serving(MODEL, 'Assessed')
        self.discovery_sequence([
            dict(cli=dict(initializing=True, models=[]), api=dict(data=[])),
            dict(cli=dict(initializing=False, models=[assessing]), api=dict(data=[])),
            dict(cli=dict(initializing=False, models=[assessing]), api=dict(data=[])),
            dict(cli=dict(initializing=False, models=[assessed]), api=dict(data=[])),
            dict(cli=dict(initializing=False, models=[assessed]), api=dict(data=[metadata()])),
        ])
        config = self.home/'.magnitude/config.json'
        before = json.dumps(dict(modelIdleTimeoutMinutes=15, onboarding='complete',
            models=dict(locations=[], paths={}, added=[], hidden=[], drafters={}), theme='system'))
        config.write_text(before)
        self.env.update(ANTHROPIC_AUTH_TOKEN='fixture', SSH_AUTH_SOCK='fixture',
                        MAGNITUDE_HOST='0.0.0.0', HTTPS_PROXY='fixture',
                        HTTP_PROXY='fixture', NODE_OPTIONS='fixture', OTHER='fixture')
        def run(runtime):
            return subprocess.run([str(ROOT/f'scripts/{runtime}-agent-run'), '--provider', 'local',
                '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                env=self.env | dict(CAPTURE=str(self.home/runtime)), capture_output=True,
                text=True, timeout=12)
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(run, 'codex')
            try:
                self.wait_for(self.starts.exists)
                second = pool.submit(run, 'claude')
                self.wait_for(lambda: (self.home/'contended').exists())
            finally:
                (self.home/'hold').unlink(missing_ok=True)
            for result in (first.result(), second.result()):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, '')
        self.check_card(json.loads((self.home/'codex').read_text())['card'])
        self.assertEqual(json.loads((self.home/'claude').read_text())['settings']['env']['ANTHROPIC_MODEL'], MODEL)
        self.assertEqual(self.launch('local_claude ping')['ANTHROPIC_MODEL'], MODEL)
        self.assertEqual(self.launch()['model'], MODEL)
        traces = list(self.home.glob('trace-*'))
        self.assertEqual(len(traces), 4)
        for trace in traces:
            self.assertEqual(trace.read_text().splitlines(), ['cli', 'api'] * 5)
        self.assertFalse((self.home/'finished').exists())
        start, = map(json.loads, self.starts.read_text().splitlines())
        self.assertTrue(start['session'])
        self.assertEqual(start['cwd'], '/')
        self.assertEqual(start['streams'], [True]*3)
        self.assertEqual(start['fds'], [])
        self.assertEqual(start['env']['HOME'], str(self.home))
        self.assertEqual(start['env']['PATH'], '/usr/bin:/bin:/usr/sbin:/sbin')
        self.assertFalse(set(self.env).intersection(start['env']) - {'HOME', 'PATH'})
        self.assertEqual(config.read_text(), before)

    def test_contender_notices_failed_start_without_relaunch(self):
        self.cold_service()
        self.hold_until_contention()
        (self.home/'fail').touch()
        with ThreadPoolExecutor(2) as pool:
            leader = pool.submit(self.run_shell, 'local_codex ping')
            try:
                self.wait_for(self.starts.exists)
                peer = pool.submit(self.run_shell, 'local_claude ping')
                self.wait_for(lambda: (self.home/'contended').exists())
            finally:
                (self.home/'hold').unlink(missing_ok=True)
            first, second = leader.result(timeout=4), peer.result(timeout=4)
        self.assertNotEqual(first.returncode, 0)
        self.assertIn('status 23', first.stderr)
        self.assertNotEqual(second.returncode, 0)
        self.assertIn('startup failed', second.stderr)
        self.assertNotIn('Timed out', second.stderr)
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)
        self.assertFalse(self.capture.exists())

    def test_initializing_service_disappears_without_relaunch(self):
        self.cold_service()
        (self.home/'absent').unlink()
        (self.home/'disappear').touch()
        (self.home/'response').write_text('{"service":"magnitude-acn","state":{"_tag":"Starting"}}200')
        result = self.run_shell('local_claude ping')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('service stopped', result.stderr)
        self.assertEqual(len(self.health.read_text().splitlines()), 2)
        self.assertFalse(self.starts.exists())

    def test_reused_session_leader_does_not_suppress_start(self):
        self.cold_service()
        lock = self.home/'.magnitude/.agent-tools-serve.lock'
        lock.write_text('1234:Mon Dec 21 08:59:59 2026')
        with self.module.open('a') as module:
            module.write('\nos.getsid = lambda pid: pid\n')
        self.check_card(self.launch())
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)
        self.assertEqual(lock.read_bytes(), b'')

    def test_unverifiable_start_record_expires(self):
        self.cold_service()
        (self.home/'no-ps').touch()
        lock = self.home/'.magnitude/.agent-tools-serve.lock'
        lock.write_text('1234:Mon Dec 21 09:00:00 2026')
        timestamp = lock.stat().st_mtime_ns
        with self.module.open('a') as module:
            module.write('\nos.getsid = lambda pid: pid\nSTART_TIMEOUT = 1\n')
        result = self.run_shell('local_claude ping')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Timed out', result.stderr)
        self.assertFalse(self.starts.exists())
        self.assertEqual(lock.stat().st_mtime_ns, timestamp)
        os.utime(lock, (1, 1))
        self.check_card(self.launch())
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)

    def test_retry_after_timeout_waits_for_same_foreground_process(self):
        self.cold_service()
        (self.home/'hold').touch()
        with self.module.open('a') as module:
            module.write('\nSTART_TIMEOUT = 0.8\n')
        for runtime in ('claude', 'codex'):
            result = self.run_shell('local_' + runtime + ' ping')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Timed out', result.stderr)
        self.assertFalse(self.capture.exists())
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)
        record = (self.home/'.magnitude/.agent-tools-serve.lock').read_text()
        self.assertRegex(record, r'^\d+:Mon Dec 21 09:00:00 2026$')
        (self.home/'hold').unlink()
        self.wait_for(lambda: not (self.home/'absent').exists())
        self.assertEqual(self.launch()['model'], MODEL)

    def test_slow_then_initializing_service_is_reused(self):
        self.cold_service()
        (self.home/'absent').unlink()
        (self.home/'.magnitude/config.json').write_text('{"network":{"enabled":true}}')
        (self.home/'slow').touch()
        (self.home/'initializing').touch()
        (self.home/'response').write_text('{"service":"magnitude-acn","state":{"_tag":"Initializing"}}503')
        self.assertEqual(self.launch()['model'], MODEL)
        self.assertEqual(len(self.health.read_text().splitlines()), 3)
        self.assertFalse(self.starts.exists())

    def test_disabled_network_and_idle_unloading_allow_startup(self):
        self.cold_service()
        config = self.home/'.magnitude/config.json'
        before = '{"modelIdleTimeoutMinutes":null,"network":{"enabled":false,"port":10100}}'
        config.write_text(before)
        self.check_card(self.launch())
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)
        self.assertEqual(config.read_text(), before)

    def test_stale_codex_route_cannot_start_default_service(self):
        self.cold_service()
        base = self.home/'.codex/config.toml'
        base.write_text(base.read_text().replace('10100', '10101'))
        result = self.run_shell('local_codex ping')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('sync-codex-agent.sh', result.stderr)
        self.assertFalse(self.health.exists())
        self.assertFalse(self.starts.exists())

    def test_startup_gate_socket_and_discovery_share_one_origin(self):
        self.cold_service()
        # Change only the staged origin and the fixture's expected socket.
        origin = 'http://127.0.0.2:10101'
        self.module.write_text(self.module.read_text()
            .replace('ORIGIN = "http://127.0.0.1:10100"', f'ORIGIN = "{origin}"')
            .replace('assert address == ("127.0.0.1", 10100)', 'assert address == ("127.0.0.2", 10101)'))
        value = FACTORY['default']['local']['claude'] | dict(base_url=origin+'/inference/anthropic')
        private_doc(self.home, {'default': {'local': {'claude': value}}})
        self.serve([metadata(OTHER), metadata()], [installed(OTHER), installed(MODEL, 'Ready')])
        self.assertEqual(self.launch('local_claude ping')['ANTHROPIC_MODEL'], MODEL)
        self.assertEqual(set(self.health.read_text().splitlines()), {origin+'/health'})
        self.assertEqual((self.home/'requested').read_text(), origin+'/inference/v1/models')
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)

    def test_offline_checks_and_legacy_launch_do_not_import_magnitude(self):
        self.module.unlink()
        result = subprocess.run([sys.executable, str(self.bins/'agent-endpoint.py'), '--check',
                                 '--provider', 'local', '--runtime', 'codex'],
                                env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        value = FACTORY['default']['local']['claude'] | dict(base_url='http://localhost:8080', upstream_model=OTHER)
        private_doc(self.home, {'default': {'local': {'claude': value}}})
        self.assertEqual(self.launch('local_claude ping')['ANTHROPIC_MODEL'], OTHER)

    def test_occupied_port_and_timeout_do_not_launch(self):
        self.cold_service()
        (self.home/'absent').unlink()
        with self.module.open('a') as module:
            module.write('\nSTART_TIMEOUT = 0.7\n')
        for reply in ('not-json200', '{"service":"other","state":{"_tag":"Ready"}}200',
                      '{"service":"magnitude-acn","state":{"_tag":"Ready"}}302',
                      '{"service":"magnitude-acn","state":{"_tag":"Initializing"}}200'):
            (self.home/'response').write_text(reply)
            result = self.run_shell('local_claude ping')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Timed out' if 'Initializing' in reply else 'occupied', result.stderr)
        self.assertFalse(self.starts.exists())
        self.assertFalse(self.capture.exists())

    def test_missing_cli_denied_port_unsafe_config_and_failed_serve(self):
        self.cold_service()
        def fails(message):
            result = self.run_shell('local_codex ping')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(message, result.stderr)
            self.assertFalse(self.capture.exists())
        self.cli.chmod(0o600)
        fails('Missing or non-executable')
        self.cli.chmod(0o755)
        (self.home/'denied').touch()
        fails('loopback')
        (self.home/'denied').unlink()
        config = self.home/'.magnitude/config.json'
        for raw in ('{', '[]', '{"models":NaN}', '{"host":"0.0.0.0"}', '{"port":10101}', '{"allowLan":true}',
                    '{"modelIdleTimeoutMinutes":false}', '{"network":null}',
                    '{"network":{"enabled":true}}', '{"network":{"enabled":0}}',
                    '{"network":{"enabled":false,"bind":"0.0.0.0"}}', '{"network":{"bind":"::"}}',
                    '{"network":{"enabled":false,"port":10101}}', '{"network":{"port":"10100"}}',
                    '{"network":{"port":10101,"port":10100}}', '{"network":{"listen":"*"}}'):
            config.write_text(raw)
            fails('config.json')
            self.assertEqual(config.read_text(), raw)
        config.unlink()
        self.assertFalse(self.starts.exists())
        (self.home/'fail').touch()
        fails('status 23')
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)

    def test_preflight_cloud_and_bare_codex_do_not_probe_or_start(self):
        self.cold_service()
        for runtime in ('claude', 'codex'):
            runner = f'{runtime}-agent-run'
            (self.bins/runner).symlink_to(ROOT/'scripts'/runner)
            result = subprocess.run(['bash', str(ROOT/'scripts/sub-agent-preflight'),
                '--runtime', runtime, '--provider', 'local', '--cwd', str(self.home),
                '--task', 'offline fixture'], env=self.env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        cloud = FACTORY['default']['mimo']['claude'] | dict(api_key='fixture')
        private_doc(self.home, {'default': {'mimo': {'claude': cloud}}})
        for command in ('mimo_claude ping', 'CODEX_HOME="$HOME/.codex" codex -p local'):
            result = self.run_shell(command)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.health.exists())
        self.assertFalse(self.starts.exists())

    def test_sandbox_check_and_nonliteral_endpoints_never_start(self):
        self.cold_service()
        helper = self.bins/'agent-endpoint.py'
        for runtime in ('claude', 'codex'):
            result = subprocess.run([sys.executable, str(helper), '--check', '--provider', 'local',
                                     '--runtime', runtime], env=self.env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.health.exists())
        self.env['AGENT_SANDBOX_ACTIVE'] = '1'
        for runtime in ('claude', 'codex'):
            result = self.run_shell('local_' + runtime + ' ping')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('manually', result.stderr)
        del self.env['AGENT_SANDBOX_ACTIVE']
        for runtime in ('claude', 'codex'):
            value = FACTORY['default']['local'][runtime]
            base = value['base_url']
            for url in (base+'/', base.replace('10100','10101'), base.replace('127.0.0.1','localhost'),
                        base.replace('http:', 'https:'), base.replace('http:', 'HTTP:')):
                private_doc(self.home, {'default': {'local': {runtime: value | dict(base_url=url)}}})
                result = self.run_shell('local_' + runtime + ' ping')
                self.assertNotEqual(result.returncode, 0, url)
                self.assertIn('Cannot reach', result.stderr)
        self.assertFalse(self.starts.exists())
        self.assertFalse(self.capture.exists())

    def check_selection(self, runtime):
        self.assertEqual((self.home/'requested').read_text(), 'http://127.0.0.1:10100/inference/v1/models')
        captured = json.loads(self.capture.read_text())
        if runtime == 'claude':
            settings = captured['settings']['env']
            self.assertEqual(settings['ANTHROPIC_BASE_URL'], 'http://127.0.0.1:10100/inference/anthropic')
            self.assertEqual(settings['ANTHROPIC_MODEL'], MODEL)
            self.assertEqual(settings['CLAUDE_CODE_EFFORT_LEVEL'], 'max')
            self.assertEqual(settings['CLAUDE_CODE_MAX_CONTEXT_TOKENS'], '262144')
            self.assertEqual(settings['CLAUDE_CODE_AUTO_COMPACT_WINDOW'], '229376')
            self.assertEqual(captured['auth'], 'local')
            self.assertFalse(any('OUTPUT' in key for key in settings))
        else:
            self.check_card(captured['card'])
            provider = captured['base']['model_providers']['local_llama']
            self.assertEqual(provider['base_url'], 'http://127.0.0.1:10100/inference/v1')
            self.assertEqual(provider['wire_api'], 'responses')
            self.assertFalse(provider['requires_openai_auth'])
            self.assertIn('model="'+MODEL+'"', captured['argv'])
        self.assertEqual(self.health.read_text().splitlines()[-1], 'http://127.0.0.1:10100/health')

    def check_card(self, card):
        self.assertEqual(card['model'], MODEL)
        self.assertEqual(card['model_provider'], 'local_llama')
        self.assertEqual(card['model_reasoning_effort'], 'max')
        self.assertEqual(card['model_context_window'], 262144)
        self.assertEqual(card['model_auto_compact_token_limit'], 229376)
        self.assertEqual(card['sandbox_mode'], 'danger-full-access')
        self.assertEqual(card['approval_policy'], 'on-request')
        self.assertEqual(card['approvals_reviewer'], 'auto_review')
        self.assertNotIn('model_max_output_tokens', card)
        entry, guardian = json.loads(Path(card['model_catalog_json']).read_text())['models']
        self.assertEqual(entry['slug'], MODEL)
        self.assertEqual(entry['default_reasoning_level'], 'max')
        self.assertEqual([x['effort'] for x in entry['supported_reasoning_levels']], ['low','high','max'])
        self.assertEqual(entry['context_window'], 262144)
        self.assertEqual(entry['max_context_window'], 262144)
        self.assertEqual(entry['tool_mode'], 'direct')
        self.assertFalse(entry['use_responses_lite'])
        self.assertEqual(guardian['slug'], 'codex-auto-review')
        self.assertEqual(guardian['tool_mode'], 'direct')

    def test_defaults_reach_interactive_and_both_runners(self):
        self.assertEqual(FACTORY['default']['local']['codex']['api_key'], '')
        self.serve([metadata(OTHER), metadata()], [installed(OTHER), installed(MODEL, 'Ready')])
        for runtime in ('claude', 'codex'):
            with self.subTest(runtime=runtime, path='interactive'):
                self.clear_markers()
                done = self.run_shell('local_'+runtime+' ping')
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout, '')
                self.check_selection(runtime)
            with self.subTest(runtime=runtime, path='runner'):
                self.clear_markers()
                done = subprocess.run([str(ROOT / f'scripts/{runtime}-agent-run'), '--provider',
                    'local', '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                    env=self.env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout, '')
                self.check_selection(runtime)

    def test_health_paths_trailing_slashes_and_private_precedence(self):
        cases = [
            ('claude', 'http://127.0.0.1:10100/inference/anthropic/', 'http://127.0.0.1:10100/health'),
            ('codex', 'http://127.0.0.1:10100/inference/v1/', 'http://127.0.0.1:10100/health'),
            ('claude', 'http://127.0.0.1:8080/', 'http://127.0.0.1:8080/health'),
            ('codex', 'http://127.0.0.1:8080/v1/', 'http://127.0.0.1:8080/health'),
            ('claude', 'http://private.example/custom/', 'http://private.example/custom/health'),
            ('codex', 'http://private.example/custom/v1/', 'http://private.example/custom/health'),
            ('codex', 'http://inference/v1', 'http://inference/health'),
            ('claude', 'http://inference/v1/', 'http://inference/v1/health'),
            ('codex', 'https://inference/inference/v1/', 'https://inference/health'),
            ('claude', 'https://inference/inference/anthropic/', 'https://inference/health'),
            ('codex', 'http://private.example/custom/inference/v1/', 'http://private.example/custom/inference/health'),
            ('claude', 'http://private.example/custom/inference/anthropic/', 'http://private.example/custom/inference/anthropic/health'),
            ('codex', 'http://private.example/inference/anthropic/', 'http://private.example/inference/anthropic/health'),
            ('claude', 'http://private.example/inference/v1/', 'http://private.example/inference/v1/health'),
        ]
        for runtime, url, expected in cases:
            with self.subTest(runtime=runtime, url=url):
                self.clear_markers()
                value = copy.deepcopy(FACTORY['default']['local'][runtime])
                value['base_url'] = url
                value['upstream_model'] = MODEL
                config = private_doc(self.home, {'default':{}, 'override':{'local':{runtime:value}}})
                before = config.read_bytes()
                if runtime == 'codex':
                    base = self.home / '.codex/config.toml'
                    base.write_text((ROOT/'codex-agent/model-providers.toml').read_text().replace(
                        FACTORY['default']['local']['codex']['base_url'], url.rstrip('/')))
                done = self.run_shell('local_' + runtime + ' ping')
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.health.read_text().splitlines()[-1], expected)
                self.assertEqual(config.read_bytes(), before)

    def test_codex_trailing_slash_discovers_on_normalized_route_without_startup(self):
        self.cold_service()
        value = FACTORY['default']['local']['codex'].copy()
        value['base_url'] += '/'
        private_doc(self.home, {'default': {'local': {'codex': value}}})
        self.assertNotEqual(self.run_shell('local_codex ping').returncode, 0)
        self.assertFalse(self.starts.exists())
        (self.home/'absent').unlink()
        self.serve([metadata(OTHER), metadata()], [installed(MODEL, 'Loading'), installed(OTHER)])
        self.check_card(self.launch())
        self.check_selection('codex')
        self.assertFalse(self.starts.exists())

    def test_failed_health_prevents_native_launch_for_both_runners(self):
        (self.home/'response').write_text('{"service":"unrelated"}200')
        for runtime in ('claude', 'codex'):
            self.clear_markers()
            done = subprocess.run([str(ROOT / f'scripts/{runtime}-agent-run'), '--provider',
                'local', '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                env=self.env, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertFalse(self.capture.exists())

    def test_only_curl_gets_explicit_trust_roots(self):
        roots = dict(CURL_CA_BUNDLE='/fixture/ca bundle', SSL_CERT_FILE='/fixture/cert.pem',
                     SSL_CERT_DIR='/fixture/certs')
        self.env.update(roots, ANTHROPIC_AUTH_TOKEN='fixture-token', EXTRA_SECRET='fixture-secret')
        curl = self.bins/'curl'
        curl.write_text(curl.read_text().replace(" assert '--write-out'", f"""
 assert all(os.environ.get(k)==v for k,v in {roots!r}.items())
 assert 'ANTHROPIC_AUTH_TOKEN' not in os.environ and 'EXTRA_SECRET' not in os.environ
 assert '--write-out'"""))
        self.cli.write_text(self.cli.read_text() + f"""
assert not set({roots!r}).intersection(os.environ)
assert 'EXTRA_SECRET' not in os.environ
""")
        self.assertEqual(self.launch()['model'], MODEL)

    def test_initializing_inventory_prevents_launch(self):
        with self.module.open('a') as module:
            module.write('\nSTART_TIMEOUT = 1\n')
        inventory = json.loads(self.inventory.read_text())
        self.inventory.write_text(json.dumps(inventory | {'initializing': True}))
        done = self.run_shell('local_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Timed out', done.stderr)
        self.assertIn('initializing', done.stderr)
        self.assertFalse(self.capture.exists())

    def test_assessment_timeout_never_selects_a_partial_list(self):
        with self.module.open('a') as module:
            module.write('\nSTART_TIMEOUT = 1\n')
        self.serve([metadata()], [serving(MODEL, 'Assessed'), serving(OTHER, 'Assessing')])
        done = self.run_shell('local_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Timed out', done.stderr)
        self.assertFalse(self.capture.exists())

    def test_assessment_does_not_select_the_first_advertised_model(self):
        other = serving(OTHER, 'Assessed')
        self.discovery_sequence([
            dict(cli=dict(models=[other, serving(MODEL, 'Assessing')]), api=dict(data=[metadata(OTHER)])),
            dict(cli=dict(models=[other, serving(MODEL, 'Assessed')]), api=dict(data=[metadata(OTHER)])),
            dict(cli=dict(models=[other, serving(MODEL, 'Assessed')]), api=dict(data=[metadata(OTHER), metadata()])),
        ])
        done = self.run_shell('local_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Multiple Magnitude models', done.stderr)
        self.assertFalse(self.capture.exists())
        value = FACTORY['default']['local']['codex'] | dict(upstream_model=MODEL)
        private_doc(self.home, {'default': {'local': {'codex': value}}})
        self.check_card(self.launch())

    def test_permanent_discovery_errors_are_not_retried(self):
        one, two = serving(MODEL, 'Assessed'), serving(OTHER, 'Assessed')
        for cli, api, reason in (
                (dict(models=[]), dict(data=[]), 'No servable'),
                (dict(models=[one, two]), dict(data=[metadata(), metadata(OTHER)]), 'Multiple'),
                (dict(models=[one], initializing=0), dict(data=[]), 'initialization state'),
                (dict(models=[one | dict(servingState=None)]), dict(data=[]), 'serving state'),
                (dict(models=[serving(MODEL, 'Assessing')]), dict(data=None), 'data list'),
                (dict(models=[one, serving(OTHER, 'Assessing')]), dict(data=[metadata(context=False)]),
                 'context_length'),
                (dict(models=[one]), dict(data=[metadata(context=False)]), 'context_length'),
                (dict(models=None), dict(data=[]), 'models list')):
            with self.subTest(reason=reason):
                self.discovery_sequence([
                    dict(cli=cli, api=api),
                    dict(cli=dict(models=[one]), api=dict(data=[metadata()])),
                ])
                done = self.run_shell('local_claude ping')
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(reason, done.stderr)
                self.assertFalse(self.capture.exists())

    def test_assessed_but_unadvertised_model_has_only_a_short_grace_period(self):
        self.discovery_sequence([dict(cli=dict(models=[serving(MODEL, 'Assessed')]), api=dict(data=[]))])
        done = self.run_shell('local_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('No servable Magnitude model', done.stderr)
        trace, = self.home.glob('trace-*')
        self.assertEqual(trace.read_text().splitlines(), ['cli', 'api'] * 4)
        self.assertFalse(self.capture.exists())

    def test_failed_inventory_during_assessment_stops_discovery(self):
        self.discovery_sequence([dict(cli=dict(models=[serving(MODEL, 'Assessing')]), api=dict(data=[]))])
        with self.cli.open('a') as cli:
            cli.write("""
if (home/'listed').exists(): sys.exit(1)
(home/'listed').touch()
""")
        done = self.run_shell('local_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('magnitude models list', done.stderr)
        trace, = self.home.glob('trace-*')
        self.assertEqual(trace.read_text().splitlines(), ['cli', 'api', 'cli'])
        self.assertFalse(self.capture.exists())

    def test_desktop_launcher_composes_defaults_without_opening_app(self):
        # Redirect only OS app discovery/open in the fixture copy. Everything
        # from endpoint lookup through real desktop config composition executes.
        app = self.home / 'ChatGPT.app'
        app.mkdir()
        launcher = self.home / 'launchers.zsh'
        launcher.write_text((ROOT / 'scripts/agent-tools.zsh').read_text()
            .replace('/Applications/ChatGPT.app', str(app))
            .replace('/usr/bin/open', str(self.bins / 'fake-open')))
        self.env['AGENT_TOOLS_FILE'] = str(launcher)
        composer = self.bins / 'compose-codex-app-config.py'
        shutil.copy2(ROOT / 'scripts/compose-codex-app-config.py', composer)
        composer.chmod(0o755)  # Match sync-agent-tools.sh's install mode.
        self.assertEqual(shutil.which(composer.name, path=self.env['PATH']), str(composer))
        self.write_stub('fake-open', 'import sys\n')
        self.cold_service()
        done = self.run_shell('local_codex_app "$2"', str(self.home))
        self.assertEqual(done.returncode, 0, done.stderr)
        app_root = self.home / '.codex-agent/app-data/local'
        first, = app_root.glob('*/home/config.toml')
        composed = tomllib.loads(first.read_text())
        self.check_card(composed)
        self.assertEqual(composed['model_providers']['local_llama']['base_url'],
                         'http://127.0.0.1:10100/inference/v1')
        self.assertEqual(set(self.health.read_text().splitlines()), {'http://127.0.0.1:10100/health'})
        self.assertEqual(len(self.starts.read_text().splitlines()), 1)
        self.inherit_codex_effort()
        self.serve([metadata(OTHER, 65536, [])], [installed(OTHER)])
        done = self.run_shell('local_codex app "$2"', str(self.home))
        self.assertEqual(done.returncode, 0, done.stderr)
        second, = set(app_root.glob('*/home/config.toml')) - {first}
        changed = tomllib.loads(second.read_text())
        self.assertEqual(changed['model'], OTHER)
        self.assertEqual(changed['model_reasoning_effort'], 'none')
        self.assertEqual(changed['model_auto_compact_token_limit'], 57344)
        self.assertEqual(tomllib.loads(first.read_text()), composed)

        # Recreate the same effective selection at a different HOME path.
        moved = self.home/'relocated home'
        stage_cards(moved/'.codex')
        shutil.copy2(self.home/'.codex/config.toml', moved/'.codex')
        shutil.copytree(self.source.parent, moved/'.codex/model-catalogs')
        shutil.copytree(self.home/'.magnitude', moved/'.magnitude')
        for path in (self.metadata, self.inventory):
            shutil.copy2(path, moved)
        self.env['HOME'] = str(moved)
        done = self.run_shell('local_codex_app "$2"', str(moved))
        self.assertEqual(done.returncode, 0, done.stderr)
        relocated, = (moved/'.codex-agent/app-data/local').glob('*/home/config.toml')
        self.assertEqual(relocated.relative_to(moved), second.relative_to(self.home))
        self.assertTrue(Path(tomllib.loads(relocated.read_text())['model_catalog_json']).is_relative_to(moved))

    def launch(self, command='local_codex exec ping'):
        self.capture.unlink(missing_ok=True)
        done = self.run_shell(command)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(self.capture.read_text())
        return result['card'] if 'card' in result else result['settings']['env']

    def inherit_codex_effort(self):
        base = self.home/'.codex/config.toml'
        base.write_text('model_reasoning_effort = "high"\n' + base.read_text())

    def check_claude_reasoning_disabled(self):
        settings = self.launch('local_claude ping')
        self.assertEqual(settings['CLAUDE_CODE_EFFORT_LEVEL'], 'auto')
        self.assertEqual(settings['MAX_THINKING_TOKENS'], '0')
        self.assertFalse(any('OUTPUT' in key for key in settings))
        self.assertEqual(json.loads(self.capture.read_text())['inherited'], {})

    def test_private_default_only_breaks_idle_ties(self):
        config = copy.deepcopy(FACTORY['default']['local'])
        for value in config.values():
            self.assertEqual(value['upstream_model'], '')
            value['upstream_model'] = MODEL
        path = private_doc(self.home, {'default': {'local': config}})
        before = path.read_bytes()
        other = metadata(OTHER, 131072, ['high', 'low', 'bogus'])
        other['architecture']['input_modalities'] = ['text']
        for state in ('Ready', 'Requested', 'Loading'):
            self.serve([metadata(), other], [installed(MODEL), installed(OTHER, state)])
            card = self.launch()
            self.assertEqual(card['model'], OTHER)
            self.assertEqual(card['model_reasoning_effort'], 'high')
            self.assertEqual(card['model_context_window'], 131072)
            self.assertEqual(card['model_auto_compact_token_limit'], 114688)
            entry = json.loads(Path(card['model_catalog_json']).read_text())['models'][0]
            self.assertEqual(entry['input_modalities'], ['text'])
            self.assertEqual(entry['default_reasoning_level'], 'high')
            claude = self.launch('local_claude ping')
            self.assertEqual(claude['ANTHROPIC_MODEL'], OTHER)
            self.assertEqual(claude['CLAUDE_CODE_SUBAGENT_MODEL'], OTHER)
            self.assertEqual(claude['CLAUDE_CODE_EFFORT_LEVEL'], 'high')
            self.assertEqual(claude['CLAUDE_CODE_AUTO_COMPACT_WINDOW'], '114688')
            self.assertEqual(claude['CLAUDE_CODE_MAX_CONTEXT_TOKENS'], '131072')
        self.serve([other, metadata()], [installed(OTHER), installed(MODEL, 'Stopped')])
        self.assertEqual(self.launch()['model'], MODEL)
        installing = dict(modelId=MODEL, acquisitionState=dict(_tag='Installing'))
        self.serve([metadata(), other], [installing, installed(OTHER)])
        self.assertEqual(self.launch()['model'], OTHER)
        self.assertEqual(before, path.read_bytes())

    def test_static_id_is_only_a_template_for_discovery_and_old_pairs_are_rejected(self):
        catalog.stage_local_default(NATIVE, self.home/'.codex', OTHER)
        self.stage_catalog(NATIVE)
        value = FACTORY['default']['local']['codex'] | {'upstream_model': OTHER}
        private_doc(self.home, {'default': {'local': {'codex': value}}})
        before = self.source.read_bytes()
        self.assertEqual(self.launch()['model'], MODEL)
        self.serve([metadata(OTHER), metadata()], [installed(OTHER), installed(MODEL, 'Ready')])
        self.assertEqual(self.launch()['model'], MODEL)
        self.assertEqual(before, self.source.read_bytes())
        for change in ({'slug': MODEL}, {'description': 'Third-party model profile'}):
            doc = json.loads(before)
            doc['models'][-1].update(change)
            self.source.write_text(json.dumps(doc))
            self.capture.unlink(missing_ok=True)
            done = self.run_shell('local_codex ping')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('sync-codex-agent.sh', done.stderr)
            self.assertFalse(self.capture.exists())

    def test_residency_across_acquisition_states_requires_exact_api_id(self):
        for acquisition in ('UpdateAvailable', 'Updating', 'UpdateFailed', 'OptimizationPending',
                            'Optimizing', 'RemoveFailed', 'External'):
            with self.subTest(acquisition=acquisition):
                self.serve([metadata(), metadata(OTHER)],
                           [installed(MODEL, 'Stopped'), installed(OTHER, 'Ready', acquisition)])
                self.assertEqual(self.launch()['model'], OTHER)
        for acquisition in ('Removing', 'Installing', 'Unavailable'):
            with self.subTest(acquisition=acquisition):
                self.serve([metadata(), metadata(OTHER)],
                           [installed(MODEL, 'Ready', acquisition), installed(OTHER)])
                self.assertEqual(self.launch()['model'], OTHER)
        self.serve([metadata(), metadata(OTHER)],
                   [installed(MODEL), installed(OTHER.upper(), 'Requested', 'Updating')])
        self.clear_markers()
        done = self.run_shell('local_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('missing active', done.stderr)
        self.assertFalse(self.capture.exists())

    def test_failed_residency_is_ineligible_and_stopping_requires_retry(self):
        failed = installed(MODEL, 'Failed')
        for state in ('Stopped', 'Ready'):
            self.serve([metadata(), metadata(OTHER)], [failed, installed(OTHER, state)])
            self.assertEqual(self.launch()['model'], OTHER)
        self.clear_markers()
        self.serve([metadata()], [failed])
        done = self.run_shell('local_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('load errors', done.stderr)
        self.assertFalse(self.capture.exists())
        self.serve([metadata(), metadata(OTHER)], [installed(OTHER), installed(MODEL, 'Stopping')])
        done = self.run_shell('local_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertRegex(done.stderr, 'stopping.*retry')
        self.assertFalse(self.capture.exists())

    def test_bad_responses_and_ambiguity_prevent_launch(self):
        one, two = installed(MODEL), installed(OTHER)
        cases = [
            ([], []), ([metadata()], [dict(modelId=MODEL, acquisitionState=dict(_tag='Installing'))]),
            ([metadata(), metadata(OTHER)], [one, two]),
            ([metadata(), metadata(OTHER)], [installed(MODEL,'Ready'), installed(OTHER,'Loading')]),
            ([metadata()], [one, installed(OTHER, 'Ready')]),
            ([metadata()], [installed(MODEL, 'Unknown')]),
            ([metadata(), metadata()], [one]), ([metadata()], [one, one]),
            ([metadata('bad"\nmodel')], [one]), ([metadata('x'*513)], [one]),
            ([metadata(context=True)], [one]), ([metadata(context=2**60)], [one]),
            ([metadata(context='262144')], [one]), ([metadata(efforts='max')], [one]),
        ]
        for models, inventory in cases:
            self.serve(models, inventory)
            done = self.run_shell('local_codex ping')
            self.assertNotEqual(done.returncode, 0, done.stderr)
            self.assertIn('Magnitude', done.stderr)
            self.assertFalse(self.capture.exists())
        self.serve([metadata()], [one])
        for raw in ['{"data":[],"data":[]}', 'invalid', ' '*4200000 + self.metadata.read_text()]:
            self.metadata.write_text(raw)
            done = self.run_shell('local_claude ping')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('/inference/v1/models', done.stderr)
            self.assertFalse(self.capture.exists())
        self.serve([metadata()], [one])
        self.cli.unlink()
        done = self.run_shell('local_claude ping')
        self.assertIn('magnitude models list', done.stderr)
        self.assertFalse(self.capture.exists())

    def test_other_origins_never_consult_local_inventory_and_custom_paths_are_static(self):
        self.cli.unlink()
        value = FACTORY['default']['local']['claude'] | dict(
            base_url='http://127.0.0.1:9100/inference/anthropic/', upstream_model=OTHER)
        private_doc(self.home, {'default': {}, 'override': {'local': {'claude':value}}})
        self.assertEqual(self.launch('local_claude ping')['ANTHROPIC_MODEL'], MODEL)
        self.assertEqual((self.home/'requested').read_text(), 'http://127.0.0.1:9100/inference/v1/models')
        value['base_url'] = 'http://localhost:8080/custom'
        private_doc(self.home, {'default': {}, 'override': {'local': {'claude':value}}})
        self.metadata.unlink()
        self.assertEqual(self.launch('local_claude ping')['ANTHROPIC_MODEL'], OTHER)

    def test_concurrent_launches_isolate_catalogs_and_effective_caps(self):
        doc = json.loads(self.source.read_text())
        doc['models'][-1]['effective_context_window_percent'] = 80
        self.source.write_text(json.dumps(doc))
        original = self.source.read_bytes()
        card = self.home/'.codex/local.config.toml'
        card_before = card.read_bytes()
        # Different launch snapshots with the same model ID in one shared home.
        def run(context):
            env = self.env | dict(CAPTURE=str(self.home/f'capture-{context}'), TMPDIR=str(self.home/str(context)))
            Path(env['TMPDIR']).mkdir()
            (Path(env['TMPDIR'])/'metadata').write_text(json.dumps(dict(data=[metadata(context=context)])))
            done = subprocess.run(['zsh', '-f', '-c', 'source "$AGENT_TOOLS_FILE"; local_codex ping'],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(Path(env['CAPTURE']).read_text())['card']
        curl = self.bins/'curl'
        curl.write_text(curl.read_text().replace("home/'metadata'", "Path(os.environ['TMPDIR'])/'metadata'"))
        with ThreadPoolExecutor(2) as pool:
            first, second = pool.map(run, (65536, 131072))
        self.assertNotEqual(first['model_catalog_json'], second['model_catalog_json'])
        for settings in (first, second):
            entry = json.loads(Path(settings['model_catalog_json']).read_text())['models'][0]
            self.assertEqual(entry['context_window'], settings['model_context_window'])
            self.assertEqual(settings['model_auto_compact_token_limit'], entry['context_window'] * 80 // 100)
        self.assertEqual(original, self.source.read_bytes())
        self.assertEqual(card_before, card.read_bytes())

    def test_sandbox_only_writes_catalog_in_staged_home(self):
        sandbox = self.home / 'state/codex'
        sandbox.mkdir(parents=True)
        shared = self.home / '.codex'
        (sandbox/'config.toml').write_text((shared/'local.config.toml').read_text() +
                                           (shared/'config.toml').read_text())
        (sandbox/'local.config.toml').write_text('')
        self.env['AGENT_SANDBOX_CODEX_HOME'] = str(sandbox)
        card = self.launch()
        self.assertTrue(Path(card['model_catalog_json']).is_relative_to(sandbox))
        self.assertEqual(list(self.source.parent.iterdir()), [self.source])

    @unittest.skipUnless(shutil.which('codex'), 'native Codex parser prerequisite missing')
    def test_native_dynamic_catalog_with_and_without_effort(self):
        self.stage_catalog(catalog.run_codex_debug_models())
        for levels in (['max','high'], ['minimal'], ['none'], []):
            self.serve([metadata(efforts=levels)], [installed(MODEL)])
            card = self.launch()
            result = catalog.native_models(Path(card['model_catalog_json']))
            entry, = (m for m in result['models'] if m['slug'] == MODEL)
            expected = levels[0] if levels else None
            self.assertEqual(entry.get('default_reasoning_level'), expected)
            self.assertEqual(card.get('model_reasoning_effort'), expected)
            if not expected:
                self.assertNotIn('model_reasoning_effort', card)
            if levels in (['none'], [], ['minimal']):
                self.check_claude_reasoning_disabled()

    def test_no_effort_resets_inherited_defaults_and_honors_explicit_none(self):
        self.env.update(CLAUDE_CODE_EFFORT_LEVEL='high', MAX_THINKING_TOKENS='4096')
        for efforts in ([], ['none']):
            self.serve([metadata(efforts=efforts)], [installed(MODEL)])
            self.check_claude_reasoning_disabled()
            card = self.launch()
            self.assertEqual(card.get('model_reasoning_effort'), 'none' if efforts else None)
        self.inherit_codex_effort()
        for efforts in ([], ['none'], ['unknown']):
            self.serve([metadata(efforts=efforts)], [installed(MODEL)])
            card = self.launch()
            self.assertEqual(card['model_reasoning_effort'], 'none')
            self.assertIn('model_reasoning_effort="none"', json.loads(self.capture.read_text())['argv'])
            entry = json.loads(Path(card['model_catalog_json']).read_text())['models'][0]
            self.assertFalse(entry['supports_reasoning_summaries'])
            self.assertEqual([r['effort'] for r in entry['supported_reasoning_levels']],
                             ['none'] if 'none' in efforts else [])
        self.serve([metadata(efforts=['none', 'low'])], [installed(MODEL)])
        self.assertEqual(self.launch()['model_reasoning_effort'], 'low')
        claude = self.launch('local_claude ping')
        self.assertEqual(claude['CLAUDE_CODE_EFFORT_LEVEL'], 'low')
        self.assertNotIn('MAX_THINKING_TOKENS', claude)
        self.assertEqual(json.loads(self.capture.read_text())['inherited'], {})

    def test_stale_catalog_route_and_disabled_reasoning(self):
        path = Path(self.launch()['model_catalog_json'])
        path.write_text('damaged')
        self.check_card(self.launch())
        model = metadata()
        model['supported_parameters'] = ['tools']
        self.serve([model], [installed(MODEL)])
        self.env.update(CLAUDE_CODE_EFFORT_LEVEL='max', MAX_THINKING_TOKENS='8192')
        self.check_claude_reasoning_disabled()
        updated = self.launch()
        self.assertNotIn('model_reasoning_effort', updated)
        self.assertNotEqual(updated['model_catalog_json'], str(path))
        self.clear_markers()
        base = self.home/'.codex/config.toml'
        base.write_text(base.read_text().replace('10100', '10101'))
        done = self.run_shell('local_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('sync-codex-agent.sh', done.stderr)
        self.assertFalse(self.capture.exists())

    def test_discovery_errors_reach_runner_before_native_exec(self):
        self.serve([metadata(), metadata(OTHER)], [installed(MODEL), installed(OTHER)])
        for runtime in ('claude', 'codex'):
            done = subprocess.run([str(ROOT / f'scripts/{runtime}-agent-run'), '--provider',
                'local', '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                env=self.env, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('upstream_model', done.stderr)
            self.assertFalse(self.capture.exists())

    @unittest.skipUnless(shutil.which('codex'), 'native Codex parser prerequisite missing')
    def test_native_profile_uses_launch_catalog(self):
        # debug models does not accept -p. A local mcp list reads the real
        # layered config without starting a session or calling the model.
        native = catalog.run_codex_debug_models()
        catalog.stage_local_default(native, self.home/'.codex', OTHER)
        self.stage_catalog(native)
        self.assertEqual(catalog.native_models(self.source)['models'][-1]['slug'], OTHER)
        self.inherit_codex_effort()
        self.serve([metadata(efforts=[])], [installed(MODEL)])
        card = self.launch('local_codex mcp list')
        self.assertEqual(card['model_reasoning_effort'], 'none')
        args = json.loads(self.capture.read_text())['argv']
        self.source.write_text('{}')
        def parse():
            return subprocess.run([shutil.which('codex'), *args], cwd=self.home,
                                  env=self.env | dict(CODEX_HOME=str(self.home/'.codex')),
                                  capture_output=True, text=True, timeout=10)
        done = parse()
        self.assertEqual(done.returncode, 0, done.stderr)
        Path(card['model_catalog_json']).write_text('{}')
        self.assertNotEqual(parse().returncode, 0)
