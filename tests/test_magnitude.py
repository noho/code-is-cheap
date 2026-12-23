"""Offline Magnitude defaults through real helpers, launchers, runners and catalog assembly."""
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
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


class MagnitudeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.bins = self.home / 'bin'
        stage_helper(self.bins)
        self.module = self.bins / 'magnitude_discovery.py'
        stage_cards(self.home / '.codex')
        (self.home / '.codex/config.toml').write_text(
            (ROOT / 'codex-agent/model-providers.toml').read_text())
        self.source = self.home / '.codex/model-catalogs/magnitude.json'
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
        self.write_stub('curl', SNAPSHOT_READER + r"""
url=sys.argv[-1]
assert sys.argv[1]=='-q' and '--globoff' in sys.argv
assert not any(a.startswith('--location') or a.startswith('-L') for a in sys.argv)
if url.endswith('/models'):
 (home/'requested').write_text(url)
 assert '--write-out' in sys.argv
 if (home/'absent').exists(): sys.exit(7)
 if (home/'response').exists():
  print((home/'response').read_text(),end='')
  (home/'response').unlink()
 else:
  print(read_snapshot('api', home/'metadata')+'200',end='')
else:
 with (home/'health.txt').open('a') as f: f.write(url+'\n')
 if (home/'absent').exists(): sys.exit(7)
""")
        self.cli = self.home/'.magnitude/bin/magnitude'
        self.cli.parent.mkdir(parents=True)
        self.write_stub(self.cli, SNAPSHOT_READER + """
with (home/'cli-calls').open('a') as f: print(' '.join(sys.argv[1:]),file=f)
assert sys.argv[1:]==['models','list','--json']
assert 'ANTHROPIC_AUTH_TOKEN' not in os.environ
print(read_snapshot('cli', home/'inventory'))
""")
        for runtime in ('claude', 'codex'):
            self.write_stub(runtime, '''import json,os,sys,tomllib
from pathlib import Path
args=sys.argv[1:]
value={'argv':args, 'tool_search':os.environ.get('ENABLE_TOOL_SEARCH')}
if '--settings' in args:
 value['settings']=json.loads(args[args.index('--settings')+1])
 value['auth']=os.environ.get('ANTHROPIC_AUTH_TOKEN')
 value['inherited']={k:os.environ[k] for k in ('CLAUDE_CODE_EFFORT_LEVEL','MAX_THINKING_TOKENS','CLAUDE_CODE_AUTO_MODE_MODEL') if k in os.environ}
else:
 home=Path(os.environ['CODEX_HOME'])
 value['card']=tomllib.loads((home/'magnitude.config.toml').read_text())
 value['base']=tomllib.loads((home/'config.toml').read_text())
 for i, arg in enumerate(args):
  if arg=='-c': value['card'].update(tomllib.loads(args[i+1]))
Path(os.environ['CAPTURE']).write_text(json.dumps(value))
''')

    def stage_catalog(self, native):
        with patch.object(catalog, 'CATALOG_DIR', self.source.parent):
            output = catalog.assemble(native, 'magnitude', self.home / '.codex')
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

    def test_public_names_titles_and_resume(self):
        done = self.run_shell("local_claude() { :; }; local_codex() { :; }; local_codex_app() { :; }; "
                              "start_magnitude() { print manual; }; stop_magnitude() { print manual; }; "
                              'source "$1"; '
                              "(( ! $+functions[local_claude] && ! $+functions[local_codex] "
                              "&& ! $+functions[local_codex_app] && $+functions[start_magnitude] "
                              "&& $+functions[stop_magnitude] ))")
        self.assertEqual(done.returncode, 0)
        self.env['TMUX'] = 'fixture'
        self.write_stub('tmux', "import sys\nfrom pathlib import Path\n"
                        "(Path.home()/'title').write_text(' '.join(sys.argv[1:]))")
        for runtime in ('claude', 'codex'):
            self.launch(f'magnitude_{runtime} --title')
            self.assertEqual((self.home/'title').read_text(), f'select-pane -T {runtime.title()}Agent-Magnitude')
        self.launch('magnitude_codex --resume=saved-id')
        args = json.loads(self.capture.read_text())['argv']
        self.assertEqual(args[0], 'resume')
        self.assertEqual(args[-3:], ['-p', 'magnitude', 'saved-id'])

    def test_provider_catalog_help_results_and_retired_provider(self):
        (self.home/'.codex/local.config.toml').write_text('model_provider="local_llama"\n')
        for runtime in ('claude', 'codex'):
            runner = ROOT/f'scripts/{runtime}-agent-run'
            def run(*args):
                return subprocess.run([str(runner), *args], env=self.env, cwd=self.home,
                                      capture_output=True, text=True, timeout=12)
            providers = run('--list-providers').stdout.splitlines()
            self.assertEqual(providers.count('magnitude'), 1)
            self.assertNotIn('local', providers)
            help_text = run('--help').stdout
            self.assertIn('--provider magnitude', help_text)
            self.assertNotIn('--provider local', help_text)
            self.clear_markers()
            old = run('--provider', 'local', '--prompt', 'offline')
            self.assertEqual(old.returncode, 2)
            self.assertIn('unsupported provider: local', old.stderr)
            self.assertFalse(self.capture.exists())
            with (self.bins/runtime).open('a') as native:
                native.write("""
if '--settings' in args:
 print(json.dumps(dict(type='result',subtype='success',session_id='fixture',result='PONG')))
else:
 print(json.dumps(dict(type='thread.started',thread_id='fixture')))
 print(json.dumps(dict(type='turn.started')))
 print(json.dumps(dict(type='item.completed',item=dict(type='agent_message',text='PONG'))))
 print(json.dumps(dict(type='turn.completed')))
""")
            done = run('--provider', 'magnitude', '--prompt', 'offline')
            self.assertEqual(done.returncode, 0, done.stderr)
            report = json.loads(done.stdout)
            self.assertEqual((report['provider'], report['runtime'], report['final_answer']),
                             ('magnitude', runtime, 'PONG'))

    def test_old_private_provider_inert_and_new_keys_take_precedence(self):
        self.assertNotIn('local', FACTORY['default'])
        obsolete = dict(base_url='https://obsolete.invalid/v1', api_key='obsolete-key', upstream_model=OTHER)
        path = private_doc(self.home, {'default': {'local': {'codex': obsolete}}, 'override': {'local': 3}})
        before = path.read_bytes()
        for runtime in ('codex', 'claude'):
            result = subprocess.run([sys.executable, str(self.bins/'agent-endpoint.py'),
                                     '--provider', 'local', '--runtime', runtime], env=self.env,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn('obsolete', result.stdout + result.stderr)
            self.launch(f'magnitude_{runtime} ping')
            self.check_selection(runtime)
        self.assertEqual(path.read_bytes(), before)
        value = FACTORY['default']['magnitude']['claude']
        selected = dict(value, base_url='https://studio.lan/inference/anthropic', api_key='')
        private_doc(self.home, {'default': {'magnitude': {'claude': value}},
                                'override': {'magnitude': {'claude': selected}, 'local': {'claude': obsolete}}})
        self.assertEqual(self.launch('magnitude_claude ping')['ANTHROPIC_BASE_URL'], selected['base_url'])
        self.assertEqual(json.loads(self.capture.read_text())['auth'], 'local')

    def test_invalid_magnitude_routes_fail_before_probe_even_with_id(self):
        for runtime, value in FACTORY['default']['magnitude'].items():
            path = '/inference/' + ('v1' if runtime == 'codex' else 'anthropic')
            for bad in ('http://host/custom'+path, 'http://host/v1', 'http://host',
                        'http://host/inference/'+('anthropic' if runtime == 'codex' else 'v1'),
                        'ftp://host'+path, 'https://host:65536'+path, 'http://host:0'+path,
                        'https://fixture-secret@host'+path, 'https://host'+path+'?key=fixture-secret',
                        'https://host'+path+'#fixture-secret', 'https://host\\bad'+path):
                with self.subTest(runtime=runtime, url=bad):
                    route = dict(value, base_url=bad, upstream_model=OTHER)
                    private_doc(self.home, {'default': {'magnitude': {runtime: route}}})
                    done = self.run_shell(f'magnitude_{runtime} ping')
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn(f'magnitude.{runtime}.base_url', done.stderr)
                    self.assertNotIn('fixture-secret', done.stdout + done.stderr)
                    self.assertFalse((self.home/'requested').exists())
                    self.assertFalse(self.capture.exists())
                    self.assert_no_server_actions()

    def assert_no_server_actions(self):
        self.assertFalse(self.health.exists())
        self.assertFalse((self.home/'cli-calls').exists())
        self.assertFalse((self.home/'.magnitude/.agent-tools-serve.lock').exists())

    def test_unavailable_service_is_manual_even_with_cli(self):
        (self.home/'absent').touch()
        for sandbox in ('', '1'):
            self.env['AGENT_SANDBOX_ACTIVE'] = sandbox
            for runtime in ('claude', 'codex'):
                done = self.run_shell(f'magnitude_{runtime} ping')
                self.assertNotEqual(done.returncode, 0)
                self.assertIn('Start Magnitude manually', done.stderr)
                self.assertFalse(self.capture.exists())
                self.assert_no_server_actions()

    def test_api_only_loopback_and_no_config_dependency(self):
        (self.home/'.magnitude/config.json').write_text('invalid')
        self.check_card(self.launch())
        self.assertEqual((self.home/'cli-calls').read_text().splitlines(), ['models list --json'])
        (self.home/'cli-calls').unlink()
        shutil.rmtree(self.home/'.magnitude')
        self.check_card(self.launch())
        self.assertEqual(self.launch('magnitude_claude ping')['ANTHROPIC_MODEL'], MODEL)
        self.assertFalse((self.home/'.magnitude').exists())
        self.assert_no_server_actions()

    def test_stale_codex_route_fails_before_discovery(self):
        self.configure_remote()
        base = self.home/'.codex/config.toml'
        base.write_text(base.read_text().replace('studio.lan', 'stale.lan'))
        result = self.run_shell('magnitude_codex ping')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('sync-codex-agent.sh', result.stderr)
        self.assertFalse((self.home/'requested').exists())
        self.assert_no_server_actions()

    def test_offline_checks_do_not_import_discovery(self):
        self.module.unlink()
        result = subprocess.run([sys.executable, str(self.bins/'agent-endpoint.py'), '--check',
                                 '--provider', 'magnitude', '--runtime', 'codex'],
                                env=self.env, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_offline_tools_sync_and_reload_use_only_new_install(self):
        dest = self.home/'installed'
        tools = dest/'agent-tools.zsh'
        env = self.env | dict(AGENT_TOOLS_TARGET=str(tools), AGENT_RUN_BIN_DIR=str(dest),
                              AGENT_TOOLS_FILE=str(tools), PATH=str(dest)+':'+self.env['PATH'])
        private = self.configure_remote()
        before = private.read_bytes()
        done = subprocess.run(['bash', str(ROOT/'scripts/sync-agent-tools.sh')],
                              env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(private.read_bytes(), before)
        module = dest/'magnitude_discovery.py'
        self.assertEqual(module.read_bytes(), (ROOT/'scripts/magnitude_discovery.py').read_bytes())
        self.assertEqual(module.stat().st_mode & 0o777, 0o644)
        self.assertFalse((dest/'local_magnitude.py').exists())
        self.assertFalse((self.home/'requested').exists())
        self.assert_no_server_actions()
        self.module.unlink()
        for runtime in ('claude', 'codex'):
            done = subprocess.run([str(dest/f'{runtime}-agent-run'), '--provider', 'magnitude',
                                   '--cwd', str(self.home), '--prompt', 'offline', '--detail'],
                                  env=env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(self.capture.exists())
            self.capture.unlink()
        self.assert_no_server_actions()

    def test_preflight_cloud_and_bare_codex_do_not_probe_or_start(self):
        for runtime in ('claude', 'codex'):
            runner = f'{runtime}-agent-run'
            (self.bins/runner).symlink_to(ROOT/'scripts'/runner)
            result = subprocess.run(['bash', str(ROOT/'scripts/sub-agent-preflight'),
                '--runtime', runtime, '--provider', 'magnitude', '--cwd', str(self.home),
                '--task', 'offline fixture'], env=self.env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn(f'launcher=magnitude_{runtime}', result.stdout.splitlines())
            old = subprocess.run(['bash', str(ROOT/'scripts/sub-agent-preflight'),
                '--runtime', runtime, '--provider', 'local', '--cwd', str(self.home),
                '--task', 'offline fixture'], env=self.env, capture_output=True, text=True)
            self.assertNotEqual(old.returncode, 0)
            self.assertIn('command=', old.stdout.splitlines())
        cloud = FACTORY['default']['mimo']['claude'] | dict(api_key='fixture')
        private_doc(self.home, {'default': {'mimo': {'claude': cloud}}})
        for command in ('mimo_claude ping', 'CODEX_HOME="$HOME/.codex" codex -p magnitude'):
            result = self.run_shell(command)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.home/'requested').exists())
        self.assert_no_server_actions()

    def test_offline_validation_and_key_policy(self):
        helper = self.bins/'agent-endpoint.py'
        for runtime in ('claude', 'codex'):
            result = subprocess.run([sys.executable, str(helper), '--check', '--provider', 'magnitude',
                                     '--runtime', runtime], env=self.env, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        value = FACTORY['default']['magnitude']['codex'] | dict(api_key='fixture-private')
        private_doc(self.home, {'default': {'magnitude': {'codex': value}}})
        for args in (['--check'], ['--field', 'api_key']):
            result = subprocess.run([sys.executable, str(helper), '--provider', 'magnitude',
                                     '--runtime', 'codex', *args], env=self.env, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn(b'fixture-private', result.stdout + result.stderr)
        self.assertFalse((self.home/'requested').exists())
        self.assert_no_server_actions()

    def check_selection(self, runtime):
        self.assertEqual((self.home/'requested').read_text(), 'http://127.0.0.1:10100/inference/v1/models')
        captured = json.loads(self.capture.read_text())
        if runtime == 'claude':
            settings = captured['settings']['env']
            self.assertEqual(settings['ANTHROPIC_BASE_URL'], 'http://127.0.0.1:10100/inference/anthropic')
            self.assertEqual(settings['ANTHROPIC_MODEL'], MODEL)
            self.assertEqual(settings['CLAUDE_CODE_AUTO_MODE_MODEL'], MODEL)
            self.assertEqual(settings['CLAUDE_CODE_EFFORT_LEVEL'], 'max')
            self.assertEqual(settings['CLAUDE_CODE_MAX_CONTEXT_TOKENS'], '262144')
            self.assertEqual(settings['CLAUDE_CODE_AUTO_COMPACT_WINDOW'], '229376')
            self.assertEqual(captured['auth'], 'local')
            self.assertFalse(any('OUTPUT' in key for key in settings))
        else:
            self.assertIsNone(captured['tool_search'])
            self.check_card(captured['card'])
            provider = captured['base']['model_providers']['magnitude']
            self.assertEqual(provider['base_url'], 'http://127.0.0.1:10100/inference/v1')
            self.assertEqual(provider['wire_api'], 'responses')
            self.assertFalse(provider['requires_openai_auth'])
            self.assertIn('model="'+MODEL+'"', captured['argv'])
        self.assertFalse(self.health.exists())

    def check_card(self, card):
        self.assertEqual(card['model'], MODEL)
        self.assertEqual(card['model_provider'], 'magnitude')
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
        self.assertEqual(FACTORY['default']['magnitude']['codex']['api_key'], '')
        self.serve([metadata(OTHER), metadata()], [installed(OTHER), installed(MODEL, 'Ready')])
        for runtime in ('claude', 'codex'):
            with self.subTest(runtime=runtime, path='interactive'):
                self.clear_markers()
                done = self.run_shell('magnitude_'+runtime+' ping')
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout, '')
                self.check_selection(runtime)
            with self.subTest(runtime=runtime, path='runner'):
                self.clear_markers()
                done = subprocess.run([str(ROOT / f'scripts/{runtime}-agent-run'), '--provider',
                    'magnitude', '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                    env=self.env, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout, '')
                self.check_selection(runtime)

    def test_claude_tool_search_default_and_overrides(self):
        (self.bins/'claude-agent-run').symlink_to(ROOT/'scripts/claude-agent-run')
        cloud = FACTORY['default']['mimo']['claude'] | dict(api_key='fixture')
        private_doc(self.home, {'default': {'mimo': {'claude': cloud}}})
        for provider in ('magnitude', 'mimo'):
            default = 'false' if provider == 'magnitude' else None
            for command in (f'{provider}_claude ping',
                            f'claude-agent-run --provider {provider} --cwd "$HOME" --prompt ping --detail'):
                for override in (None, 'true', 'auto:5', ''):
                    with self.subTest(command=command, override=override):
                        if override is None:
                            self.env.pop('ENABLE_TOOL_SEARCH', None)
                        else:
                            self.env['ENABLE_TOOL_SEARCH'] = override
                        self.launch(command)
                        captured = json.loads(self.capture.read_text())
                        self.assertEqual(captured['tool_search'], self.env.get('ENABLE_TOOL_SEARCH', default))
                        self.assertNotIn('ENABLE_TOOL_SEARCH', ' '.join(captured['argv']))

    def configure_remote(self, claude='http://192.168.1.20:10100', codex='https://studio.lan:9443',
                         model='', key='local'):
        routes = dict(claude=dict(base_url=claude+'/inference/anthropic/', upstream_model=model, api_key=key),
                      codex=dict(base_url=codex+'/inference/v1/', upstream_model=model, api_key=''))
        base = self.home/'.codex/config.toml'
        text = base.read_text()
        previous = tomllib.loads(text)['model_providers']['magnitude']['base_url']
        base.write_text(text.replace(previous, routes['codex']['base_url'].rstrip('/')))
        return private_doc(self.home, {'default': {}, 'override': {'magnitude': routes}})

    def test_lan_https_remote_runners_use_only_selected_api(self):
        self.configure_remote()
        shutil.rmtree(self.home/'.magnitude')
        for runtime, origin in (('claude', 'http://192.168.1.20:10100'), ('codex', 'https://studio.lan:9443')):
            done = subprocess.run([str(ROOT / f'scripts/{runtime}-agent-run'), '--provider',
                'magnitude', '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            captured = json.loads(self.capture.read_text())
            if runtime == 'claude':
                settings = captured['settings']['env']
                base = settings['ANTHROPIC_BASE_URL']
                self.assertEqual(base, origin+'/inference/anthropic')
                self.assertEqual(base+'/v1/messages', origin+'/inference/anthropic/v1/messages')
                self.assertEqual(settings['ANTHROPIC_MODEL'], MODEL)
                self.assertEqual(settings['CLAUDE_CODE_AUTO_COMPACT_WINDOW'], '229376')
            else:
                self.check_card(captured['card'])
                self.assertEqual(captured['base']['model_providers']['magnitude']['base_url'],
                                 origin+'/inference/v1')
            self.assertEqual((self.home/'requested').read_text(), origin+'/inference/v1/models')
            self.assert_no_server_actions()
            self.assertFalse((self.home/'.magnitude').exists())

    def test_remote_ambiguity_and_exact_id(self):
        self.serve([metadata(), metadata(OTHER)], [installed(MODEL, 'Ready')])
        self.configure_remote()
        for runtime in ('claude', 'codex'):
            result = self.run_shell(f'magnitude_{runtime} ping')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('upstream_model', result.stderr)
            self.assertFalse(self.capture.exists())
        self.configure_remote(model=OTHER)
        self.assertEqual(self.launch()['model'], OTHER)
        self.assertEqual(self.launch('magnitude_claude ping')['ANTHROPIC_MODEL'], OTHER)
        self.assert_no_server_actions()

    def test_forwarded_loopback_skips_cli_and_fails_closed_when_offline(self):
        origin = 'http://127.0.0.1:10101'
        self.configure_remote(claude=origin, codex=origin)
        self.inventory.write_text('invalid')
        self.check_card(self.launch())
        self.assertEqual(self.launch('magnitude_claude ping')['ANTHROPIC_MODEL'], MODEL)
        self.capture.unlink()
        (self.home/'absent').touch()
        for runtime in ('claude', 'codex'):
            done = self.run_shell(f'magnitude_{runtime} ping')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('Cannot reach Magnitude', done.stderr)
            self.assertEqual((self.home/'requested').read_text(), origin+'/inference/v1/models')
            self.assertFalse(self.capture.exists())
            self.assert_no_server_actions()

    def test_claude_discovery_bearer_only_on_stdin_and_no_redirects(self):
        key = 'private-fixture-41'
        self.configure_remote(claude='https://studio.lan', key=key)
        curl = self.bins/'curl'
        curl.write_text(curl.read_text().replace('url=sys.argv[-1]', r"""
url=sys.argv[-1]
key='private-fixture-41'
assert key not in repr(sys.argv) and key not in repr(dict(os.environ))
if url=='https://studio.lan/inference/v1/models':
 assert sys.argv[sys.argv.index('--header')+1]=='@-'
 assert sys.stdin.read()=='Authorization: Bearer '+key+'\n'
else:
 assert '--header' not in sys.argv and not sys.stdin.read()
"""))
        self.check_card(self.launch())
        result = self.run_shell('magnitude_claude ping')
        self.assertEqual(result.returncode, 0, result.stderr)
        captured = json.loads(self.capture.read_text())
        self.assertEqual(captured['auth'], key)
        self.assertNotIn(key, repr(captured['argv']) + result.stdout + result.stderr)
        self.capture.unlink()
        for status in ('302', '401', '403'):
            (self.home/'response').write_text(self.metadata.read_text()+status)
            result = self.run_shell('magnitude_claude ping')
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('redirected' if status == '302' else 'denied access', result.stderr)
            self.assertNotIn(key, result.stdout + result.stderr)
            self.assertFalse(self.capture.exists())
        self.serve([metadata(key)], [])
        result = self.run_shell('magnitude_claude ping')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(key, result.stdout + result.stderr)
        self.assertFalse(self.capture.exists())
        self.assert_no_server_actions()

    def test_http_421_reports_host_guidance_without_disclosing_request_or_response(self):
        host, key = 'private-host.invalid', 'fixture-private-token'
        self.configure_remote(claude='https://'+host, codex='https://'+host, key=key)
        for runtime, body in (('codex', ''), ('claude', 'private-response '+host+' '+key)):
            self.write_stub('curl', f"import sys\nprint({body!r}+'421', end='')\nsys.exit(22)\n")
            done = self.run_shell(f'magnitude_{runtime} ping')
            self.assertNotEqual(done.returncode, 0)
            for text in ('HTTP 421', 'server IP', 'network.allowedHosts'):
                self.assertIn(text, done.stderr)
            for sensitive in (host, key, 'private-response'):
                self.assertNotIn(sensitive, done.stdout + done.stderr)
            self.assertFalse(self.capture.exists())
            self.assert_no_server_actions()

    def test_retry_initializing_api_and_reject_redirects(self):
        self.configure_remote()
        (self.home/'response').write_text('503')
        self.check_card(self.launch())
        self.capture.unlink()
        (self.home/'response').write_text(self.metadata.read_text()+'307')
        done = self.run_shell('magnitude_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse(self.capture.exists())
        self.assert_no_server_actions()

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

    def expire_discovery_after_two_polls(self):
        # Advance only the staged module's clock, after both probes finish.
        # Each probe gets its full budget even when the test host is busy.
        with self.module.open('a') as module:
            module.write("""
from unittest.mock import Mock
time = Mock()
time.monotonic.return_value = 0
real_select = select

def select(*args, **kwargs):
    time.monotonic.return_value += DISCOVERY_TIMEOUT / 2
    return real_select(*args, **kwargs)
""")

    def test_initializing_inventory_prevents_launch(self):
        self.expire_discovery_after_two_polls()
        inventory = json.loads(self.inventory.read_text())
        self.inventory.write_text(json.dumps(inventory | {'initializing': True}))
        done = self.run_shell('magnitude_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Timed out waiting for Magnitude model discovery. Magnitude is initializing', done.stderr)
        self.assertEqual((self.home/'cli-calls').read_text().splitlines(), ['models list --json'] * 2)
        self.assertFalse(self.capture.exists())

    def test_assessment_timeout_never_selects_a_partial_list(self):
        self.expire_discovery_after_two_polls()
        self.serve([metadata()], [serving(MODEL, 'Assessed'), serving(OTHER, 'Assessing')])
        done = self.run_shell('magnitude_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Timed out waiting for Magnitude model discovery. Magnitude is assessing', done.stderr)
        self.assertEqual((self.home/'cli-calls').read_text().splitlines(), ['models list --json'] * 2)
        self.assertFalse(self.capture.exists())

    def test_assessment_does_not_select_the_first_advertised_model(self):
        other = serving(OTHER, 'Assessed')
        self.discovery_sequence([
            dict(cli=dict(models=[other, serving(MODEL, 'Assessing')]), api=dict(data=[metadata(OTHER)])),
            dict(cli=dict(models=[other, serving(MODEL, 'Assessed')]), api=dict(data=[metadata(OTHER)])),
            dict(cli=dict(models=[other, serving(MODEL, 'Assessed')]), api=dict(data=[metadata(OTHER), metadata()])),
        ])
        done = self.run_shell('magnitude_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('Multiple Magnitude models', done.stderr)
        self.assertFalse(self.capture.exists())
        value = FACTORY['default']['magnitude']['codex'] | dict(upstream_model=MODEL)
        private_doc(self.home, {'default': {'magnitude': {'codex': value}}})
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
                done = self.run_shell('magnitude_claude ping')
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(reason, done.stderr)
                self.assertFalse(self.capture.exists())

    def test_assessed_but_unadvertised_model_has_only_a_short_grace_period(self):
        self.discovery_sequence([dict(cli=dict(models=[serving(MODEL, 'Assessed')]), api=dict(data=[]))])
        done = self.run_shell('magnitude_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('No servable Magnitude model', done.stderr)
        trace, = self.home.glob('trace-*')
        self.assertEqual(trace.read_text().splitlines(), ['api', 'cli'] * 4)
        self.assertFalse(self.capture.exists())

    def test_failed_inventory_during_assessment_stops_discovery(self):
        self.discovery_sequence([dict(cli=dict(models=[serving(MODEL, 'Assessing')]), api=dict(data=[]))])
        with self.cli.open('a') as cli:
            cli.write("""
if (home/'listed').exists(): sys.exit(1)
(home/'listed').touch()
""")
        done = self.run_shell('magnitude_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('magnitude models list', done.stderr)
        trace, = self.home.glob('trace-*')
        self.assertEqual(trace.read_text().splitlines(), ['api', 'cli'] * 2)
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
        done = self.run_shell('magnitude_codex_app "$2"', str(self.home))
        self.assertEqual(done.returncode, 0, done.stderr)
        app_root = self.home / '.codex-agent/app-data/magnitude'
        first, = app_root.glob('*/home/config.toml')
        composed = tomllib.loads(first.read_text())
        self.check_card(composed)
        self.assertEqual(composed['model_providers']['magnitude']['base_url'],
                         'http://127.0.0.1:10100/inference/v1')
        self.assertFalse(self.health.exists())
        self.inherit_codex_effort()
        self.serve([metadata(OTHER, 65536, [])], [installed(OTHER)])
        done = self.run_shell('magnitude_codex app "$2"', str(self.home))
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
        done = self.run_shell('magnitude_codex_app "$2"', str(moved))
        self.assertEqual(done.returncode, 0, done.stderr)
        relocated, = (moved/'.codex-agent/app-data/magnitude').glob('*/home/config.toml')
        self.assertEqual(relocated.relative_to(moved), second.relative_to(self.home))
        self.assertTrue(Path(tomllib.loads(relocated.read_text())['model_catalog_json']).is_relative_to(moved))

        # The same model and session directory can move to another server.
        self.env['HOME'] = str(self.home)
        self.configure_remote(key='private-claude-token')
        shutil.rmtree(self.home/'.magnitude')
        done = self.run_shell('magnitude_codex app "$2"', str(self.home))
        self.assertEqual(done.returncode, 0, done.stderr)
        remote = tomllib.loads(second.read_text())
        self.assertEqual(remote['model_providers']['magnitude']['base_url'], 'https://studio.lan:9443/inference/v1')
        self.assertEqual(remote['model'], OTHER)
        self.assertNotIn('private-claude-token', second.read_text() + done.stdout + done.stderr)
        self.assertFalse(self.health.exists())

    def launch(self, command='magnitude_codex exec ping'):
        self.capture.unlink(missing_ok=True)
        done = self.run_shell(command)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(self.capture.read_text())
        return result['card'] if 'card' in result else result['settings']['env']

    def inherit_codex_effort(self):
        base = self.home/'.codex/config.toml'
        base.write_text('model_reasoning_effort = "high"\n' + base.read_text())

    def check_claude_reasoning_disabled(self):
        settings = self.launch('magnitude_claude ping')
        self.assertEqual(settings['CLAUDE_CODE_EFFORT_LEVEL'], 'auto')
        self.assertEqual(settings['MAX_THINKING_TOKENS'], '0')
        self.assertFalse(any('OUTPUT' in key for key in settings))
        self.assertEqual(json.loads(self.capture.read_text())['inherited'], {})

    def test_private_default_only_breaks_idle_ties(self):
        self.env['CLAUDE_CODE_AUTO_MODE_MODEL'] = 'stale-classifier'
        config = copy.deepcopy(FACTORY['default']['magnitude'])
        for value in config.values():
            self.assertEqual(value['upstream_model'], '')
            value['upstream_model'] = MODEL
        path = private_doc(self.home, {'default': {'magnitude': config}})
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
            claude = self.launch('magnitude_claude ping')
            self.assertEqual(claude['ANTHROPIC_MODEL'], OTHER)
            self.assertEqual(claude['CLAUDE_CODE_AUTO_MODE_MODEL'], OTHER)
            self.assertEqual(json.loads(self.capture.read_text())['inherited'], {})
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
        catalog.stage_magnitude_default(NATIVE, self.home/'.codex', OTHER)
        self.stage_catalog(NATIVE)
        value = FACTORY['default']['magnitude']['codex'] | {'upstream_model': OTHER}
        private_doc(self.home, {'default': {'magnitude': {'codex': value}}})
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
            done = self.run_shell('magnitude_codex ping')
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
        done = self.run_shell('magnitude_codex ping')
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
        done = self.run_shell('magnitude_claude ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('load errors', done.stderr)
        self.assertFalse(self.capture.exists())
        self.serve([metadata(), metadata(OTHER)], [installed(OTHER), installed(MODEL, 'Stopping')])
        done = self.run_shell('magnitude_codex ping')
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
            done = self.run_shell('magnitude_codex ping')
            self.assertNotEqual(done.returncode, 0, done.stderr)
            self.assertIn('Magnitude', done.stderr)
            self.assertFalse(self.capture.exists())
        self.serve([metadata()], [one])
        for raw in ['{"data":[],"data":[]}', 'invalid', ' '*4200000 + self.metadata.read_text()]:
            self.metadata.write_text(raw)
            done = self.run_shell('magnitude_claude ping')
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('/inference/v1/models', done.stderr)
            self.assertFalse(self.capture.exists())

    def test_concurrent_launches_isolate_catalogs_and_effective_caps(self):
        doc = json.loads(self.source.read_text())
        doc['models'][-1]['effective_context_window_percent'] = 80
        self.source.write_text(json.dumps(doc))
        original = self.source.read_bytes()
        card = self.home/'.codex/magnitude.config.toml'
        card_before = card.read_bytes()
        # Different launch snapshots with the same model ID in one shared home.
        def run(context):
            env = self.env | dict(CAPTURE=str(self.home/f'capture-{context}'), TMPDIR=str(self.home/str(context)))
            Path(env['TMPDIR']).mkdir()
            (Path(env['TMPDIR'])/'metadata').write_text(json.dumps(dict(data=[metadata(context=context)])))
            done = subprocess.run(['zsh', '-f', '-c', 'source "$AGENT_TOOLS_FILE"; magnitude_codex ping'],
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
        (sandbox/'config.toml').write_text((shared/'magnitude.config.toml').read_text() +
                                           (shared/'config.toml').read_text())
        (sandbox/'magnitude.config.toml').write_text('')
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
        claude = self.launch('magnitude_claude ping')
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
        done = self.run_shell('magnitude_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('sync-codex-agent.sh', done.stderr)
        self.assertFalse(self.capture.exists())

    def test_discovery_errors_reach_runner_before_native_exec(self):
        self.serve([metadata(), metadata(OTHER)], [installed(MODEL), installed(OTHER)])
        for runtime in ('claude', 'codex'):
            done = subprocess.run([str(ROOT / f'scripts/{runtime}-agent-run'), '--provider',
                'magnitude', '--cwd', str(self.home), '--prompt', 'offline fixture', '--detail'],
                env=self.env, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0)
            self.assertIn('upstream_model', done.stderr)
            self.assertFalse(self.capture.exists())

    @unittest.skipUnless(shutil.which('codex'), 'native Codex parser prerequisite missing')
    def test_native_profile_uses_launch_catalog(self):
        # debug models does not accept -p. A local mcp list reads the real
        # layered config without starting a session or calling the model.
        native = catalog.run_codex_debug_models()
        catalog.stage_magnitude_default(native, self.home/'.codex', OTHER)
        self.stage_catalog(native)
        self.assertEqual(catalog.native_models(self.source)['models'][-1]['slug'], OTHER)
        self.inherit_codex_effort()
        self.serve([metadata(efforts=[])], [installed(MODEL)])
        card = self.launch('magnitude_codex mcp list')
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
