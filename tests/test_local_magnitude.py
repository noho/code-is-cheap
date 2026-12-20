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
import tomllib
import unittest
from unittest.mock import patch

from test_install_endpoints import FACTORY, ROOT, private_doc, stage_helper
from test_model_catalog_generation import NATIVE, module as catalog, stage_cards

MODEL = 'hf:owner/model/x.gguf'
OTHER = 'hf:owner/other/y.gguf'


def installed(key, state='Unloaded', acquisition='Installed'):
    return dict(modelId=key, acquisitionState=dict(_tag=acquisition, residencyState=dict(_tag=state)))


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
                        TMPDIR=str(self.home), CAPTURE=str(self.capture), HEALTH=str(self.health),
                        AGENT_TOOLS_FILE=str(ROOT / 'scripts/agent-tools.zsh'))
        self.write_stub('curl', """import os,sys
from pathlib import Path
home=Path.home()
url=sys.argv[-1]
if url.endswith('/models'):
 assert '--write-out' in sys.argv and '-L' not in sys.argv
 (home/'requested').write_text(url)
 print((home/'metadata').read_text()+'200',end='')
else:
 with open(os.environ['HEALTH'],'a') as f: f.write(url+'\\n')
 sys.exit(int(os.environ.get('HEALTH_FAIL','0')))
""")
        self.cli = self.home/'.magnitude/bin/magnitude'
        self.cli.parent.mkdir(parents=True)
        self.write_stub(self.cli, """import os,sys
from pathlib import Path
assert sys.argv[1:]==['models','list','--json']
assert 'ANTHROPIC_AUTH_TOKEN' not in os.environ
print((Path.home()/'inventory').read_text())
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
                              env=self.env, capture_output=True, text=True)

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
                done = self.run_shell('_local_agent_require_service "$2"', runtime)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(self.health.read_text().splitlines()[-1], expected)
                self.assertEqual(config.read_bytes(), before)

    def test_failed_health_prevents_native_launch_for_both_runners(self):
        self.env['HEALTH_FAIL'] = '22'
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
        inventory = json.loads(self.inventory.read_text())
        self.inventory.write_text(json.dumps(inventory | {'initializing': True}))
        done = self.run_shell('local_codex ping')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('initializing', done.stderr)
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
        done = self.run_shell('local_codex_app "$2"', str(self.home))
        self.assertEqual(done.returncode, 0, done.stderr)
        app_root = self.home / '.codex-agent/app-data/local'
        first, = app_root.glob('*/home/config.toml')
        composed = tomllib.loads(first.read_text())
        self.check_card(composed)
        self.assertEqual(composed['model_providers']['local_llama']['base_url'],
                         'http://127.0.0.1:10100/inference/v1')
        self.assertEqual(self.health.read_text().strip(), 'http://127.0.0.1:10100/health')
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
