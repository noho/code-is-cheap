"""Offline local defaults through real helpers, launchers, runners and catalog assembly."""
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

MODEL = 'hf:magnitudedev/NemoChonk-Flash-422B-A24B-Preview-GGUF/IQ3_XXS/NemoChonk-Flash-422B-A24B-Preview-IQ3_XXS.gguf'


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
        self.capture = self.home / 'capture.json'
        self.health = self.home / 'health.txt'
        self.env = dict(HOME=str(self.home), PATH=str(self.bins)+':'+os.environ['PATH'],
                        TMPDIR=str(self.home), CAPTURE=str(self.capture), HEALTH=str(self.health),
                        AGENT_TOOLS_FILE=str(ROOT / 'scripts/agent-tools.zsh'))
        self.write_stub('curl', '''import os,sys
from pathlib import Path
with open(os.environ['HEALTH'],'a') as f: f.write(sys.argv[-1]+'\\n')
sys.exit(int(os.environ.get('HEALTH_FAIL','0')))
''')
        for runtime in ('claude', 'codex'):
            self.write_stub(runtime, '''import json,os,sys,tomllib
from pathlib import Path
args=sys.argv[1:]
value={'argv':args}
if '--settings' in args:
 value['settings']=json.loads(args[args.index('--settings')+1])
 value['auth']=os.environ.get('ANTHROPIC_AUTH_TOKEN')
else:
 home=Path(os.environ['CODEX_HOME'])
 value['card']=tomllib.loads((home/'local.config.toml').read_text())
 value['base']=tomllib.loads((home/'config.toml').read_text())
Path(os.environ['CAPTURE']).write_text(json.dumps(value))
''')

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

    def test_defaults_reach_interactive_and_both_runners(self):
        self.assertEqual(FACTORY['default']['local']['codex']['api_key'], '')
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

    def test_local_catalog_exact_model_and_max_effort(self):
        with patch.object(catalog, 'CATALOG_DIR', self.home / '.codex/model-catalogs'):
            output = catalog.assemble(NATIVE, 'local', self.home / '.codex')
        entry = next(m for m in output['models'] if m['slug'] == MODEL)
        self.assertEqual(entry['default_reasoning_level'], 'max')
        self.assertEqual([x['effort'] for x in entry['supported_reasoning_levels']], ['max'])
        self.assertEqual(entry['context_window'], 262144)
        self.assertEqual(entry['max_context_window'], 262144)
        self.assertEqual(entry['tool_mode'], 'direct')
        self.assertFalse(entry['use_responses_lite'])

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
        composed = tomllib.loads((self.home / '.codex-agent/app-data/local/home/config.toml').read_text())
        self.check_card(composed)
        self.assertEqual(composed['model_providers']['local_llama']['base_url'],
                         'http://127.0.0.1:10100/inference/v1')
        self.assertEqual(self.health.read_text().strip(), 'http://127.0.0.1:10100/health')
