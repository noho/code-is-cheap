"""Official snapshot assembly, native parsing and narrow sync recovery."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
GPT_PROFILES = (
    ("gpt-6-astra", "gpt-6.3-astra", "high"),
    ("gpt-6-astra-x", "gpt-6.3-astra", "xhigh"),
    ("gpt-6-astra-max", "gpt-6.3-astra", "max"),
    ("gpt-6-sol", "gpt-6.1-sol", "high"),
    ("gpt-6-sol-x", "gpt-6.1-sol", "xhigh"),
    ("gpt-6-sol-max", "gpt-6.1-sol", "max"),
)
SCRIPT = ROOT / 'scripts/patch-codex-model-catalog.py'
CARDS = ROOT / 'codex-agent/profiles'
SPEC = importlib.util.spec_from_file_location('patch_codex_model_catalog', SCRIPT)
module = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(module)
# Independent approved manifest data, with no dependency on Gateflow/Downloads.
HASHES = {
    'ds': 'd47876f3bca395fe2d9d3c7fc7312282a60da8a2479dd13b995cb8e0fe2695dd',
    'glm': '94cf9e8df540be39aa2948bf14ae665ec76699b1740d5344f499dd67fc71d1a3',
    'kimi': '61990fe840fe299eafc08460b16da5b53c720cc34ccd147e820265dd2f1f50d4',
    'mimo': '8834dc34d879b8489b7376a5a1788f0d1b696f8410fc2df3544ad38ab145601a',
    'qwen': '4bc94831cb66e43aaf4c375543f92883bfa1d3116a4065c5796c5de29e8a019c',
}
NATIVE = {'models': [
    {'slug': 'codex-auto-review', 'tool_mode': 'code_mode_only', 'use_responses_lite': True,
     'base_instructions': 'Synthetic guardian security', 'security_extension': {'keep': True}},
    {'slug': 'renamed-direct', 'base_instructions': 'Synthetic magnitude instructions',
     'shell_type': 'unified_exec', 'use_responses_lite': False, 'experimental_supported_tools': [],
     'future_schema_field': {'enabled': True}},
]}


def fixture_env(root):
    return dict(HOME=str(root / 'home'), CODEX_SHARED_HOME=str(root / 'home/.codex'),
                CODEX_AGENT_TARGET=str(root / 'home/.codex-agent'),
                PATH=f"{root / 'bin'}:{os.environ['PATH']}",
                TMPDIR=str(root), NO_PROXY='127.0.0.1,localhost')


def stage_cards(home, cards=None):
    cards = cards or home
    cards.mkdir(parents=True, exist_ok=True)
    for path in CARDS.glob('*/config.toml'):
        (cards / f'{path.parent.name}.config.toml').write_text(
            path.read_text().replace('@HOME@/.codex', str(home)))


class SessionTemplateTests(unittest.TestCase):
    """The native direct-session donor is used only by magnitude."""
    def setUp(self):
        module.warnings.clear()
        self.direct = copy.deepcopy(NATIVE['models'][1])

    def test_magnitude_donor_can_be_renamed_and_is_deep_copied(self):
        for slug in ('gpt-5.5', 'future-direct-model'):
            donor = self.direct | {'slug': slug}
            catalog = {'models': [NATIVE['models'][0], donor]}
            session = module.session_entry(catalog, 'magnitude-model', 1000000)
            self.assertEqual(session['base_instructions'], donor['base_instructions'])
            self.assertEqual(session['tool_mode'], 'direct')
            session['future_schema_field']['enabled'] = False
            self.assertTrue(donor['future_schema_field']['enabled'])

    def test_incompatible_magnitude_donors_fail_closed(self):
        for changed in ({'tool_mode': 'code_mode_only'}, {'shell_type': 'default'},
                        {'use_responses_lite': True}, {'experimental_supported_tools': ['clock']},
                        {'base_instructions': ''}, {'slug': 'codex-auto-review'}):
            with self.subTest(changed=changed):
                self.assertIsNone(module.session_entry({'models': [self.direct | changed]}, 'magnitude', 100))
        self.assertIsNone(module.session_entry({'models': [self.direct]}, self.direct['slug'], 100))

    def test_magnitude_static_fallback_skips_native_collisions_and_unsafe_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            stage_cards(home)
            path = home/'magnitude.config.toml'
            original = path.read_bytes()
            for model in ('', 'codex-auto-review', self.direct['slug'], 'x'*513, 'bad\0id'):
                module.stage_magnitude_default(NATIVE, home, model)
                self.assertEqual(path.read_bytes(), original)
            custom = 'vendor/model&tag|$(false)[1m]'
            module.stage_magnitude_default(NATIVE, home, custom)
            self.assertEqual(tomllib.loads(path.read_text())['model'], custom)
            with patch.object(module, 'CATALOG_DIR', home/'model-catalogs'):
                self.assertEqual(module.assemble(NATIVE, 'magnitude', home)['models'][-1]['slug'], custom)


class OfficialAssemblyTests(unittest.TestCase):
    def setUp(self):
        module.warnings.clear()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        stage_cards(self.home)
        self.addCleanup(patch.stopall)
        patch.object(module, 'CATALOG_DIR', self.home / 'model-catalogs').start()

    def test_hy_authored_contracts_and_guardian_independence(self):
        for profile, model, provider in (
            ('hy', 'hy4', 'hy'),
            ('hy-flash', 'hy4-flash', 'hy_flash'),
        ):
            with self.subTest(profile=profile):
                with patch.object(module, 'official_source', side_effect=AssertionError('official borrowing forbidden')), \
                     patch.object(module, 'session_entry', side_effect=AssertionError('native donor forbidden')):
                    output = module.assemble(NATIVE, profile, self.home)
                session, guardian = output['models']
                self.assertEqual(session['slug'], model)
                self.assertEqual(session['default_reasoning_level'], 'high')
                self.assertEqual([x['effort'] for x in session['supported_reasoning_levels']], ['high'])
                self.assertEqual(session['input_modalities'], ['text'])
                self.assertFalse(session['supports_search_tool'])
                self.assertFalse(session['use_responses_lite'])
                self.assertEqual(session['context_window'], 1048576)
                self.assertIn('Repository-authored', session['description'])
                self.assertNotEqual(session['base_instructions'], NATIVE['models'][1]['base_instructions'])
                self.assertEqual(guardian, NATIVE['models'][0] | {'tool_mode':'direct','use_responses_lite':False})
                card = self.home / f'{profile}.config.toml'
                self.assertEqual(tomllib.loads(card.read_text())['model_provider'], provider)
                original = card.read_text()
                for old, new in [('"high"','"max"'), ('1048576','64000'), ('786432','48000'), (model,'wrong')]:
                    card.write_text(original.replace(old,new))
                    with self.assertRaisesRegex(ValueError, 'Hy runtime contract'):
                        module.assemble(NATIVE, profile, self.home)
                card.write_text(original)

    def test_minimax_authored_contracts_and_guardian_independence(self):
        for profile, model, provider in (
            ('minimax', 'MiniMax-M4', 'minimax'),
            ('minimax-flash', 'MiniMax-M3.1-Flash', 'minimax_flash'),
        ):
            with self.subTest(profile=profile):
                with patch.object(module, 'official_source', side_effect=AssertionError('official borrowing forbidden')), \
                     patch.object(module, 'session_entry', side_effect=AssertionError('native donor forbidden')):
                    output = module.assemble(NATIVE, profile, self.home)
                session, guardian = output['models']
                self.assertEqual(session['slug'], model)
                self.assertEqual(session['default_reasoning_level'], 'max')
                self.assertEqual([x['effort'] for x in session['supported_reasoning_levels']],
                                 ['low', 'medium', 'high', 'xhigh', 'max'])
                self.assertNotIn('none', [x['effort'] for x in session['supported_reasoning_levels']])
                self.assertTrue(session['supports_reasoning_summaries'])
                self.assertTrue(session['supports_parallel_tool_calls'])
                self.assertEqual(session['apply_patch_tool_type'], 'freeform')
                self.assertEqual(session['shell_type'], 'shell_command')
                self.assertEqual(session['input_modalities'], ['text', 'image'])
                self.assertEqual(session['context_window'], 524288)
                self.assertEqual(session['max_context_window'], 524288)
                self.assertEqual(session['effective_context_window_percent'], 95)
                self.assertFalse(session['use_responses_lite'])
                self.assertIn('Repository-authored', session['description'])
                self.assertNotEqual(session['base_instructions'], NATIVE['models'][1]['base_instructions'])
                self.assertEqual(guardian, NATIVE['models'][0] | {'tool_mode':'direct','use_responses_lite':False})
                card = self.home / f'{profile}.config.toml'
                self.assertEqual(tomllib.loads(card.read_text())['model_provider'], provider)
                original = card.read_text()
                for old, new in [('"max"','"high"'), ('524288','64000'), ('393216','48000'), (model,'wrong')]:
                    card.write_text(original.replace(old,new))
                    with self.assertRaisesRegex(ValueError, 'MiniMax runtime contract'):
                        module.assemble(NATIVE, profile, self.home)
                card.write_text(original)

    def test_tracked_snapshots_and_all_official_mappings(self):
        self.assertEqual(module.SOURCE_HASHES, HASHES)
        self.assertEqual(module.OFFICIAL['glm'], ('glm', 'glm-5.3', 'glm-5.4'))
        self.assertEqual(module.OFFICIAL['glm-flash'], ('glm', 'glm-5.3', 'glm-5.3-flash'))
        self.assertEqual(module.OFFICIAL['qwen'], ('qwen', 'qwen3.8-max', 'qwen4-max'))
        self.assertEqual(module.OFFICIAL['qwen-flash'], ('qwen', 'qwen3.8-flash', 'qwen3.8-flash'))
        self.assertEqual(module.OFFICIAL['kimi'], ('kimi', 'k3', 'k3.1-pro'))
        self.assertEqual(module.OFFICIAL['kimi-flash'], ('kimi', 'k3', 'k3.2-flash'))
        self.assertEqual(len(module.OFFICIAL), 10)
        with patch.object(module, 'session_entry', side_effect=AssertionError('cloud donor forbidden')):
            for profile, (family, donor_slug, selected_slug) in module.OFFICIAL.items():
                with self.subTest(profile=profile):
                    raw = (module.SOURCE_DIR / f'{family}-model-catalogs.json').read_bytes()
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), HASHES[family])
                    source = json.loads(raw)
                    output = module.assemble(NATIVE, profile, self.home)
                    derived = selected_slug != donor_slug
                    extra = 2 if derived else 1
                    self.assertEqual(len(output['models']), len(source['models']) + extra)
                    self.assertEqual(output['models'][:-extra], source['models'])
                    self.assertEqual({k:v for k,v in output.items() if k != 'models'},
                                     {k:v for k,v in source.items() if k != 'models'})
                    selected = next(m for m in output['models'] if m['slug'] == selected_slug)
                    donor = next(m for m in source['models'] if m['slug'] == donor_slug)
                    if derived:
                        self.assertNotIn(selected_slug, [m['slug'] for m in source['models']])
                        self.assertEqual({k:v for k,v in selected.items() if k not in ('slug','display_name','description')},
                                         {k:v for k,v in donor.items() if k not in ('slug','display_name','description')})
                        self.assertIn(f'derived from official {donor_slug}', selected['display_name'])
                        self.assertEqual(
                            selected['description'],
                            f'User-authorized derivation of official {donor_slug} for {selected_slug}.',
                        )
                    else:
                        self.assertEqual(selected, donor)
                    guardian = output['models'][-1]
                    self.assertEqual({k:v for k,v in guardian.items() if k not in ('tool_mode','use_responses_lite')},
                                     {k:v for k,v in NATIVE['models'][0].items() if k not in ('tool_mode','use_responses_lite')})
                    self.assertEqual(guardian['tool_mode'], 'code_mode_only' if family == 'mimo' else 'direct')
                    self.assertEqual(guardian['use_responses_lite'], family == 'mimo')
                    if profile in {'qwen', 'qwen-flash'}:
                        self.assertNotIn('max_context_window', selected)
                        self.assertEqual(selected['shell_type'], 'default')
                    if family == 'kimi':
                        self.assertNotIn('kimi-k3', [m['slug'] for m in output['models']])
        self.assertEqual(module.warnings, [])

    def changed_source(self, family, change):
        source_dir = self.home / 'sources'
        source_dir.mkdir(exist_ok=True)
        doc = json.loads((module.SOURCE_DIR / f'{family}-model-catalogs.json').read_bytes())
        changed = change(doc)
        raw = json.dumps(changed).encode()
        (source_dir / f'{family}-model-catalogs.json').write_bytes(raw)
        patch.object(module, 'SOURCE_DIR', source_dir).start()
        patch.dict(module.SOURCE_HASHES, {family: hashlib.sha256(raw).hexdigest()}).start()
        return changed

    def test_unknown_nested_extension_preserves_copy_ownership(self):
        def change(doc):
            doc['future_root'] = {'metadata': [None, {'opaque': True}]}
            doc['models'][0]['future_nested'] = {'keep': ['x']}
            return doc
        source = self.changed_source('kimi', change)
        for profile in ('kimi', 'kimi-flash'):
            with self.subTest(profile=profile):
                generated = module.assemble(NATIVE, profile, self.home)
                self.assertEqual(generated['future_root'], source['future_root'])
                derived = generated['models'][-2]
                self.assertEqual(derived['future_nested'], source['models'][0]['future_nested'])
                derived['future_nested']['keep'].append('y')
                self.assertEqual(generated['models'][:-2], source['models'])
                self.assertEqual(module.official_source(profile), source)

    def test_source_integrity_and_missing_file_errors(self):
        with patch.object(module, 'SOURCE_DIR', self.home):
            with self.assertRaisesRegex(ValueError, 'kimi:.*k3.*No such file'):
                module.assemble(NATIVE, 'kimi', self.home)
            (self.home / 'kimi-model-catalogs.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                module.assemble(NATIVE, 'kimi', self.home)

    def test_source_mapping_and_structure_failures(self):
        changes = [lambda d: [], lambda d: {'models': []}, lambda d: {'models': [3]},
                   lambda d: {'models': [{'id':'k3'}]}, lambda d: {'models': [{'slug':' '}]},
                   lambda d: {'models': [{'slug':'other'}]},
                   lambda d: {'models': [{'slug':'k3'}, {'slug':'k3'}]},
                   lambda d: {'models': [{'slug':'k3'}, {'slug':'codex-auto-review'}]}]
        for change in changes:
            with self.subTest(change=change):
                with patch.object(module, 'SOURCE_DIR', ROOT / 'codex-agent/catalog-sources'):
                    self.changed_source('kimi', change)
                    with self.assertRaises(ValueError): module.assemble(NATIVE, 'kimi', self.home)
                patch.stopall()
                patch.object(module, 'CATALOG_DIR', self.home / 'model-catalogs').start()

    def test_card_invariants_fail_without_overwriting_output(self):
        path = self.home / 'kimi.config.toml'
        original = path.read_text()
        for old, new in [('"k3.1-pro"','"k3"'), ('"max"','"high"'),
                         ('1048576','1048577'), ('1048576','true'),
                         ('786432','786433'), ('786432','true'),
                         ('786432','0'), ('/model-catalogs/kimi.json','/wrong.json')]:
            with self.subTest(new=new):
                path.write_text(original.replace(old,new))
                with self.assertRaisesRegex(ValueError, r'kimi:.*selected slug k3\.1-pro:'):
                    module.assemble(NATIVE, 'kimi', self.home)
        path.write_text(original)

    def test_selected_budget_and_tool_semantics(self):
        for delta in ({'tool_mode':'unknown'}, {'context_window':True},
                      {'context_window':None,'max_context_window':None},
                      {'max_context_window':1}, {'effective_context_window_percent':True},
                      {'effective_context_window_percent':70}):
            with self.subTest(delta=delta):
                with patch.object(module, 'official_source', return_value={'models':[{'slug':'k3','context_window':1048576} | delta]}):
                    with self.assertRaises(ValueError): module.assemble(NATIVE, 'kimi', self.home)

    def test_guardian_drift_is_not_replaced_by_session(self):
        for models in ([], NATIVE['models']*2,
                       [NATIVE['models'][0] | {'tool_mode':'direct'}],
                       [NATIVE['models'][0] | {'use_responses_lite':False}]):
            with self.subTest(models=models):
                with self.assertRaisesRegex(ValueError, 'native guardian'):
                    module.assemble({'models':models}, 'kimi', self.home)

    def test_dry_run_native_validation_no_output_writes(self):
        output = self.home / 'not-created'
        with patch.object(module, 'native_models', return_value={}) as parser:
            profiles = ['kimi', 'kimi-flash', 'mimo', 'qwen', 'qwen-flash', 'hy-flash', 'minimax-flash']
            self.assertEqual(module.write_targets(NATIVE, profiles, True, self.home, output), len(profiles))
        self.assertEqual(parser.call_count, len(profiles))
        self.assertFalse(output.exists())


@unittest.skipUnless(shutil.which('codex'), 'native Codex parser prerequisite missing')
class NativeParserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = module.run_codex_debug_models()

    def test_all_assembled_profiles_parse_and_magnitude_fallback_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp); stage_cards(home)
            with patch.object(module,'CATALOG_DIR',home/'model-catalogs'):
                for profile in module.DEFAULT_PROFILES:
                    output = module.assemble(self.native,profile,home)
                    path = home / f'{profile}.json'; path.write_text(json.dumps(output))
                    parsed = module.native_models(path)
                    self.assertIn('models',parsed)
                    if profile == 'magnitude':
                        self.assertEqual(output['models'][:-1], module.patch(copy.deepcopy(self.native))[0]['models'])
                        selected = output['models'][-1]
                        self.assertEqual(selected['slug'], tomllib.loads((home/'magnitude.config.toml').read_text())['model'])
                        self.assertEqual(selected['default_reasoning_level'], 'max')
                        self.assertEqual([x['effort'] for x in selected['supported_reasoning_levels']], ['max'])

    def test_actual_nested_native_rejection(self):
        with tempfile.TemporaryDirectory() as temp:
            home=Path(temp); stage_cards(home)
            with patch.object(module,'CATALOG_DIR',home/'model-catalogs'):
                output=module.assemble(self.native,'kimi',home)
            output['models'][0]['truncation_policy']={'mode':'native-invalid-enum','limit':100}
            path=home/'native-malformed.json'; path.write_text(json.dumps(output))
            with self.assertRaisesRegex(ValueError,'native parser failed.*'):
                module.native_models(path)


class ConversionSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve(); self.repo=self.root/'repo'
        shutil.copytree(ROOT/'scripts',self.repo/'scripts',ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT/'codex-agent',self.repo/'codex-agent')
        shutil.copytree(ROOT/'config',self.repo/'config')
        self.home=self.root/'home/.codex'; self.home.mkdir(parents=True)
        (self.root/'bin').mkdir()
        self.env=fixture_env(self.root) | {'TEST_ROOT':str(self.root),'TEST_PYTHON':sys.executable}
        self.snapshot={}
        for name, raw in [('config.toml',b'model="gpt-6-sol"\n[projects."/synthetic"]\ntrust_level="trusted"\n'),
                          ('ds-flash.config.toml',b'previous card\n'), ('model-catalogs/ds-flash.json',b'previous catalog\n'),
                          ('glm.config.toml',b'older glm card\n')]:
            path=self.home/name; path.parent.mkdir(exist_ok=True); path.write_bytes(raw); path.chmod(0o640)
            self.snapshot[path]=(raw,0o640)
        native=self.root/'native.json'; native.write_text(json.dumps(NATIVE))
        self.env['TEST_NATIVE']=str(native)
        self.script('codex', '''import json,os,sys
from pathlib import Path
if '--bundled' in sys.argv:
    print(Path(os.environ['TEST_NATIVE']).read_text())
else:
    value=sys.argv[sys.argv.index('-c')+1].split('=',1)[1]
    path=Path(json.loads(value)); doc=json.loads(path.read_text())
    with open(Path(os.environ['TEST_ROOT'])/'parses','a') as f: f.write(path.name+'\\n')
    if any(m.get('truncation_policy',{}).get('mode')=='native-invalid-enum' for m in doc['models']):
        sys.exit('synthetic parser diagnostic: invalid truncation enum')
    assert doc['models'] and len({m['slug'] for m in doc['models']})==len(doc['models'])
    print(json.dumps(doc))
''')
        self.script('launchctl', '''import os,sys
from pathlib import Path
with open(Path(os.environ['TEST_ROOT'])/'launchctl','a') as f:f.write(' '.join(sys.argv[1:])+'\\n')
if sys.argv[1]=='print':
    if os.environ.get('TEST_SERVICE_LOADED')!='1': sys.exit(1)
    if (Path(os.environ['TEST_ROOT'])/'service-exited').exists():
        print('state = waiting\\nlast exit code = 1')
    else: print('state = running\\npid = 34567\\nstate = active')
    sys.exit(0)
if sys.argv[1]=='kickstart': sys.exit(int(os.environ.get('TEST_KICKSTART_EXIT','0')))
sys.exit(1)
''')
        self.script('lsof', '''import os,sys
from pathlib import Path
with open(Path(os.environ['TEST_ROOT'])/'lsof','a') as f:f.write(' '.join(sys.argv[1:])+'\\n')
if '-iTCP:'+os.environ.get('TEST_MISSING_PORT','') in sys.argv: sys.exit(1)
if (Path(os.environ['TEST_ROOT'])/'service-exited').exists(): sys.exit(1)
if '-p' in sys.argv and sys.argv[sys.argv.index('-p')+1]!='34567': sys.exit(1)
sys.exit(0)
''')
        self.script('sleep', '''import os
from pathlib import Path
if os.environ.get('TEST_EXIT_AFTER_SAMPLE')=='1':
    (Path(os.environ['TEST_ROOT'])/'service-exited').touch()
''')

    def script(self,name,body):
        path=self.root/'bin'/name; path.write_text(f'#!{sys.executable}\n'+body); path.chmod(0o755)

    def run_sync(self):
        return subprocess.run(['bash',str(self.repo/'scripts/sync-codex-agent.sh')],env=self.env,capture_output=True,text=True)

    def assert_restored(self):
        for path,(raw,mode) in self.snapshot.items():
            self.assertEqual(path.read_bytes(),raw,str(path)); self.assertEqual(path.stat().st_mode & 0o777,mode)
        self.assertEqual({p for p in self.home.rglob('*') if p.is_file()},set(self.snapshot))

    def assert_conversion_current(self):
        with patch.object(module,'CATALOG_DIR',self.home/'model-catalogs'):
            for profile in module.DEFAULT_PROFILES:
                card=self.home/f'{profile}.config.toml'
                expected=(self.repo/f'codex-agent/profiles/{profile}/config.toml').read_text()
                self.assertEqual(card.read_text(),expected.replace('@HOME@/.codex',str(self.home)))
                catalog=self.home/f'model-catalogs/{profile}.json'
                self.assertEqual(json.loads(catalog.read_text()),module.assemble(NATIVE,profile,self.home))
                for path in (card,catalog): self.assertEqual(path.stat().st_mode & 0o777,0o600)
        base=tomllib.loads((self.home/'config.toml').read_text())
        registry=tomllib.loads((self.repo/'codex-agent/model-providers.toml').read_text())
        self.assertEqual(base['model_providers'],registry['model_providers'])
        original=tomllib.loads(self.snapshot[self.home/'config.toml'][0].decode())
        self.assertEqual({k:v for k,v in base.items() if k!='model_providers'},original)
        self.assertEqual((self.home/'config.toml').stat().st_mode & 0o777,0o640)
        self.assertEqual((self.root/'home/.codex-agent/shim-routes.json').read_bytes(),
                         (self.repo/'codex-agent/shim-routes.json').read_bytes())
        self.assertFalse(list(self.home.glob('.catalog-stage.*')))

    def assert_loaded_service_actions(self):
        service=f'gui/{os.getuid()}/com.leo.codex-auto-review-shim'
        actions=(self.root/'launchctl').read_text().splitlines()
        self.assertEqual(actions[:2], [f'print {service}',f'kickstart -k {service}'])
        self.assertTrue(all(line==f'print {service}' for line in actions[2:]))

    def inject(self,name,n,after=False,always_after=False):
        real=shutil.which(name)
        self.script(name,f'''import os,sys,subprocess
from pathlib import Path
counter=Path(os.environ['TEST_ROOT'])/{name+'-counter'!r}
count=int(counter.read_text())+1 if counter.exists() else 1; counter.write_text(str(count))
fail=(count>={n} if {always_after!r} else count=={n})
if fail and not {after!r}: sys.exit(71)
r=subprocess.run([{real!r},*sys.argv[1:]])
if fail:sys.exit(72)
sys.exit(r.returncode)
''')

    def test_offline_magnitude_default_and_empty_override_stage_matching_pairs(self):
        private = self.home.parent/'.config/agent-tools/endpoints.json'
        private.parent.mkdir(parents=True)
        factory = json.loads((self.repo/'config/endpoints.example.json').read_text())
        magnitude = factory['default']['magnitude']
        self.assertEqual(magnitude['codex']['upstream_model'], '')
        magnitude['claude']['api_key'] = 'fixture-secret'
        magnitude['claude']['base_url'] = 'http://192.168.1.20:10100/inference/anthropic'
        magnitude['codex']['base_url'] = 'https://studio.lan:9443/inference/v1/'
        model = 'hf:owner/saved/model.gguf'
        magnitude['codex']['upstream_model'] = model
        self.script('curl', 'raise AssertionError("sync must be offline")')
        for expected in (model, 'magnitude'):
            private.write_text(json.dumps(factory))
            private.chmod(0o600)
            before = private.read_bytes()
            done = self.run_sync()
            self.assertEqual(done.returncode, 0, done.stderr)
            card = (self.home/'magnitude.config.toml').read_text()
            catalog = (self.home/'model-catalogs/magnitude.json').read_text()
            self.assertEqual(tomllib.loads(card)['model'], expected)
            self.assertEqual(json.loads(catalog)['models'][-1]['slug'], expected)
            config = (self.home/'config.toml').read_text()
            provider = tomllib.loads(config)['model_providers']['magnitude']
            self.assertEqual(provider['base_url'], 'https://studio.lan:9443/inference/v1')
            self.assertNotIn('fixture-secret', config + card + catalog + done.stdout + done.stderr)
            self.assertEqual(private.read_bytes(), before)
            factory['override'] = {'magnitude': {'codex': magnitude['codex'] | {'upstream_model': ''}}}

    def stage_retired_profile(self):
        base = self.home/'config.toml'
        base.write_text(base.read_text() + '\n# BEGIN code-is-cheap managed model providers\n'
                        '[model_providers.local_llama]\nname="retired"\n'
                        '# END code-is-cheap managed model providers\n')
        card = self.home/'local.config.toml'
        card.write_text('# `codex -p local` model card. Layered over the shared-home base config\n'
                        'model = "obsolete-model"\nmodel_provider = "local_llama"\n')
        card.chmod(0o600)
        self.snapshot[card] = (card.read_bytes(), 0o600)
        self.snapshot[base] = (base.read_bytes(), 0o640)
        return card

    def test_magnitude_sync_retires_managed_card_and_ignores_old_private_settings(self):
        old = self.stage_retired_profile()
        history = self.home/'sessions/old.jsonl'
        history.parent.mkdir()
        history.write_text('preserved')
        private = self.home.parent/'.config/agent-tools/endpoints.json'
        private.parent.mkdir(parents=True)
        obsolete = dict(base_url='http://obsolete.invalid/v1', upstream_model='obsolete-model', api_key='')
        private.write_text(json.dumps({'default': {'local': {'codex': obsolete}}, 'override': {'local': False}}))
        private.chmod(0o600)
        before = private.read_bytes()
        done = self.run_sync()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(old.exists())
        archived, = self.home.glob('.retired-local.*/local.config.toml')
        self.assertEqual(archived.read_bytes(), self.snapshot[old][0])
        providers = tomllib.loads((self.home/'config.toml').read_text())['model_providers']
        self.assertNotIn('local_llama', providers)
        self.assertEqual(providers['magnitude']['base_url'], 'http://127.0.0.1:10100/inference/v1')
        self.assertEqual(tomllib.loads((self.home/'magnitude.config.toml').read_text())['model'], 'magnitude')
        self.assertNotIn('obsolete-model', (self.home/'model-catalogs/magnitude.json').read_text())
        self.assertTrue((self.home.parent/'.codex-agent/bin/magnitude_discovery.py').is_file())
        old.write_text('model = "user-owned"\n')
        done = self.run_sync()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(old.read_text(), 'model = "user-owned"\n')
        self.assertEqual(history.read_text(), 'preserved')
        self.assertEqual(private.read_bytes(), before)

    def test_magnitude_conversion_failure_restores_registry_and_both_namespaces(self):
        self.stage_retired_profile()
        for filename in ('magnitude.config.toml', 'model-catalogs/magnitude.json'):
            path = self.home/filename
            path.write_text('preexisting '+filename)
            path.chmod(0o600)
            self.snapshot[path] = (path.read_bytes(), 0o600)
        self.inject('cmp', 1)
        done = self.run_sync()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('magnitude.config.toml', done.stdout)
        self.assert_restored()

    def test_retirement_failure_restores_old_card_after_move(self):
        self.stage_retired_profile()
        self.script('mv', f'''import sys, subprocess
result = subprocess.run([{shutil.which("mv")!r}, *sys.argv[1:]])
sys.exit(71 if '/.retired-local.' in sys.argv[-1] else result.returncode)
''')
        done = self.run_sync()
        self.assertEqual(done.returncode, 71, done.stderr)
        self.assert_restored()

    def test_success_repeat_bytes_modes_and_no_service_actions(self):
        business = self.root / 'home/.codex-agent/business'; business.mkdir(parents=True)
        business_config = business / 'config.toml'
        original = 'model="old"\nmodel_reasoning_effort="xhigh"\nnotify=["keep"]\n[desktop]\nstate="keep"\n'
        business_config.write_text(original); business_config.chmod(0o640)
        auth = business / 'auth.json'; auth.write_text('synthetic account')
        old_card = self.home / 'gpt-6-astra-xhigh.config.toml'
        old_card.write_text('model="gpt-6-astra"\nmodel_reasoning_effort="xhigh"\n'); old_card.chmod(0o600)
        first=self.run_sync(); self.assertEqual(first.returncode,0,first.stderr)
        expected = tomllib.loads(original) | {"model": "gpt-6.3-astra", "model_reasoning_effort": "high"}
        for suffix, effort in (("", "high"), ("-x", "xhigh"), ("-max", "max")):
            card = business / f"business{suffix}.config.toml"
            self.assertEqual(tomllib.loads(card.read_text()), {"model": "gpt-6.3-astra", "model_reasoning_effort": effort})
            self.assertEqual(card.stat().st_mode & 0o777, 0o600)
            self.assertFalse((self.home / card.name).exists())
        self.assertEqual(tomllib.loads(business_config.read_text()), expected)
        self.assertEqual(business_config.stat().st_mode & 0o777, 0o640)
        business_bytes = business_config.read_bytes()
        self.assertEqual(auth.read_text(), 'synthetic account')
        self.assertIn('model_reasoning_effort="xhigh"', old_card.read_text())
        self.assertEqual(tomllib.loads((self.home / 'magpie.config.toml').read_text()), {"model_provider": "mpgate"})
        self.assertNotIn("magpie", module.DEFAULT_PROFILES)
        self.assertFalse((business / 'magpie.config.toml').exists())
        for profile, model, effort in GPT_PROFILES:
            path = self.home / f'{profile}.config.toml'
            self.assertEqual(tomllib.loads(path.read_text()), {"model": model, "model_reasoning_effort": effort})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertFalse((self.home / f'model-catalogs/{profile}.json').exists())
        self.assertEqual({p.stem for p in (self.home/'model-catalogs').glob('*.json')}, set(module.DEFAULT_PROFILES))
        self.assertEqual(len(module.DEFAULT_PROFILES), 15)
        all_files={p:p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        second=self.run_sync(); self.assertEqual(second.returncode,0,second.stderr)
        self.assertEqual(business_config.read_bytes(), business_bytes)
        self.assertEqual(auth.read_text(), 'synthetic account')
        self.assertEqual(all_files,{p:p.read_bytes() for p in self.home.rglob('*') if p.is_file()})
        self.assertEqual(len((self.root/'parses').read_text().splitlines()),2*len(module.DEFAULT_PROFILES))
        self.assertTrue(all(p.stat().st_mode & 0o777==0o600 for p in self.home.glob('*.config.toml')))
        self.assertTrue(all(line.startswith('print ') for line in (self.root/'launchctl').read_text().splitlines()))
        for profile in module.OFFICIAL:
            card=tomllib.loads((self.home/f'{profile}.config.toml').read_text())
            models=json.loads(Path(card['model_catalog_json']).read_text())['models']
            self.assertEqual(len([m for m in models if m['slug']==card['model']]),1)
            self.assertEqual(card['model_reasoning_effort'],'max')

    def test_loaded_service_restart_failure_keeps_conversion_and_reports_failure(self):
        self.env.update(TEST_SERVICE_LOADED='1',TEST_KICKSTART_EXIT='77')
        done=self.run_sync()
        self.assertNotEqual(done.returncode,0)
        self.assertIn('ERROR: failed to restart launchd service: com.leo.codex-auto-review-shim',done.stderr)
        self.assertNotIn('Synced codex-agent cards',done.stdout)
        self.assertNotIn('restarted launchd service:',done.stdout)
        self.assertNotIn('conversion failed',done.stderr)
        self.assert_loaded_service_actions()
        self.assert_conversion_current()

    def test_loaded_service_restart_success_keeps_conversion_and_prints_success(self):
        self.env['TEST_SERVICE_LOADED']='1'
        done=self.run_sync()
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertIn('restarted launchd service: com.leo.codex-auto-review-shim',done.stdout)
        self.assertIn(f'Synced codex-agent cards to {self.home}',done.stdout)
        self.assertEqual(done.stderr,'')
        self.assert_loaded_service_actions()
        self.assert_conversion_current()
        ports={route['port'] for route in json.loads((self.repo/'codex-agent/shim-routes.json').read_text())['routes']}
        queries=(self.root/'lsof').read_text().splitlines()
        for port in ports:
            self.assertGreaterEqual(queries.count(f'-nP -a -p 34567 -iTCP:{port} -sTCP:LISTEN'),5)

    def test_loaded_kickstart_accepted_but_route_absent_or_job_exits_fails_sync(self):
        # Read the configured port rather than reproducing a fixed port list.
        routes=json.loads((self.repo/'codex-agent/shim-routes.json').read_text())['routes']
        missing=str(routes[-1]['port'])
        for settings in ({'TEST_MISSING_PORT':missing}, {'TEST_EXIT_AFTER_SAMPLE':'1'}):
            with self.subTest(settings=settings):
                self.env.update(TEST_SERVICE_LOADED='1',**settings)
                (self.root/'launchctl').unlink(missing_ok=True)
                done=self.run_sync()
                self.assertNotEqual(done.returncode,0)
                self.assertIn('未在所有路由端口稳定启动',done.stderr)
                self.assertIn(str(self.root/'home/.codex-agent/shim.log'),done.stderr)
                self.assertIn(missing,done.stderr)
                self.assertNotIn('Synced codex-agent cards',done.stdout)
                self.assertNotIn('restarted launchd service:',done.stdout)
                self.assertNotIn('conversion failed',done.stderr)
                self.assert_loaded_service_actions()
                self.assert_conversion_current()
                for name in settings: self.env.pop(name)

    def manual_launcher(self, target):
        prototype = target / 'bin' / 'Codex 第三方模型代理'
        prototype.parent.mkdir(parents=True, exist_ok=True)
        prototype.write_text('#!/bin/sh\nexit 77\n')
        prototype.chmod(0o755)
        label = 'com.leo.codex-auto-review-shim'
        plist = self.root / 'home/Library/LaunchAgents' / f'{label}.plist'
        plist.parent.mkdir(parents=True, exist_ok=True)
        original = plistlib.dumps({'Label': label, 'ProgramArguments': [str(prototype)]})
        plist.write_bytes(original)
        return prototype, plist, original

    def test_unsafe_launchd_destination_fails_before_sync(self):
        for layout in ('launchd-to-bin', 'bin-to-launchd', 'linked-dir', 'linked-wrapper', 'hardlink'):
            with self.subTest(layout=layout):
                target = self.home.parent / layout
                self.env.update(TEST_SERVICE_LOADED='1', CODEX_AGENT_TARGET=str(target))
                launchd = target / 'launchd'
                if layout == 'bin-to-launchd':
                    launchd.mkdir(parents=True)
                    (target / 'bin').symlink_to('launchd', target_is_directory=True)
                prototype, plist, original = self.manual_launcher(target)
                wrapper = launchd / prototype.name
                if layout == 'launchd-to-bin':
                    launchd.symlink_to('bin', target_is_directory=True)
                elif layout == 'linked-dir':
                    (target / 'other').mkdir()
                    launchd.symlink_to('other', target_is_directory=True)
                elif layout == 'linked-wrapper':
                    launchd.mkdir()
                    wrapper.symlink_to('missing')
                elif layout == 'hardlink':
                    launchd.mkdir()
                    wrapper.hardlink_to(prototype)

                done = self.run_sync()
                self.assertNotEqual(done.returncode, 0)
                self.assertIn('unsafe launchd wrapper destination', done.stderr)
                self.assertEqual(prototype.read_bytes(), b'#!/bin/sh\nexit 77\n')
                self.assertEqual(plist.read_bytes(), original)
                self.assertFalse((target / 'bin/codex-auto-review-shim').exists())
                self.assertFalse((self.root / 'launchctl').exists())
                self.assert_restored()

    def test_loaded_service_restart_uses_custom_target_and_shared_home(self):
        target=self.root/'custom agent target'
        shared=self.root/'custom shared home'
        self.env.update(TEST_SERVICE_LOADED='1', CODEX_AGENT_TARGET=str(target), CODEX_SHARED_HOME=str(shared))
        prototype, plist, original = self.manual_launcher(target)
        name = prototype.name
        wrapper = target / 'launchd' / name
        wrapper.parent.mkdir()
        wrapper.write_text('#!/bin/sh\nexit 1\n')
        # The normal HOME destination deliberately has no route file.
        done=self.run_sync()
        self.assertEqual(done.returncode,0,done.stderr)
        self.assertIn(f'Synced codex-agent cards to {shared}',done.stdout)
        self.assertTrue((target/'shim-routes.json').is_file())
        self.assertEqual(wrapper.read_bytes(), (self.repo / 'codex-agent/launchd' / name).read_bytes())
        self.assertEqual(wrapper.stat().st_mode & 0o777, 0o755)
        self.assertEqual(prototype.read_text(), '#!/bin/sh\nexit 77\n')
        self.assertEqual(plist.read_bytes(), original)
        self.assertFalse((self.root/'home/.codex-agent/shim-routes.json').exists())
        self.assert_loaded_service_actions()

    def test_stage_integrity_failure_untouched(self):
        (self.repo/'codex-agent/catalog-sources/kimi-model-catalogs.json').write_text('{}')
        done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assertIn('SHA-256',done.stderr); self.assert_restored()

    def test_native_stage_failure_untouched(self):
        native=json.loads((self.root/'native.json').read_text())
        native['models'][1]['truncation_policy']={'mode':'native-invalid-enum'}
        (self.root/'native.json').write_text(json.dumps(native))
        done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assertIn('synthetic parser diagnostic',done.stderr); self.assert_restored()

    def stage_legacy_magpie(self):
        base = self.home / "config.toml"
        registry = (self.repo / "codex-agent/model-providers.toml").read_text().replace(
            "[model_providers.mpgate]", "[model_providers.magpie]")
        base.write_text(base.read_text() + "\n# BEGIN code-is-cheap managed model providers\n" +
                        registry + "# END code-is-cheap managed model providers\n")
        self.snapshot[base] = (base.read_bytes(), 0o640)
        card = self.home / "magpie.config.toml"
        card.write_bytes(b"# magpie\r\nmodel_provider = 'magpie'  # keep\r\n"
                         b'model = "group/magpie"\r\nmodel_reasoning_effort = "high"\r\n'
                         b'[tui]\r\nscreen_reader_detection_done = true\r\ntheme = "magpie"\r\n')
        card.chmod(0o600)
        self.snapshot[card] = (card.read_bytes(), 0o600)
        return card

    def test_magpie_upgrade_preserves_preferences_current_card_and_history(self):
        card = self.stage_legacy_magpie()
        expected = card.read_bytes().replace(b"'magpie'", b"'mpgate'")
        history = {}
        for file in ("sessions/fixture.jsonl", "archived_sessions/fixture.jsonl", "state_5.sqlite"):
            path = self.home / file
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"synthetic magpie openai")
            history[path] = path.stat().st_mtime_ns
        app = self.home.parent / ".codex-agent/app-data/magpie/home/config.toml"
        app.parent.mkdir(parents=True)
        app.write_text('model_provider = "magpie"\n')
        first = self.run_sync()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(card.read_bytes(), expected)
        providers = tomllib.loads((self.home / "config.toml").read_text())["model_providers"]
        self.assertIn("mpgate", providers)
        self.assertNotIn("magpie", providers)
        before = card.stat()
        second = self.run_sync()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(card.read_bytes(), expected)
        self.assertEqual((card.stat().st_ino, card.stat().st_mtime_ns), (before.st_ino, before.st_mtime_ns))
        self.assertEqual(app.read_text(), 'model_provider = "magpie"\n')
        for path, timestamp in history.items():
            self.assertEqual(path.read_bytes(), b"synthetic magpie openai")
            self.assertEqual(path.stat().st_mtime_ns, timestamp)

    def test_magpie_invalid_and_shadowing_cards_abort_conversion(self):
        card = self.stage_legacy_magpie()
        for text in ('model_provider = "other"', 'model_provider = "magpie"\nmodel = false',
                     'model_provider = "mpgate"\nmodel_catalog_url = "fixture-secret"',
                     'model_provider = "magpie"\nmodel_catalog_json = "fixture-secret"',
                     'model_provider = "magpie"\n[model_providers.mpgate]\nname = "fixture-secret"',
                     'model_provider = "mpgate"\n[tui', 'model = "foreign"'):
            with self.subTest(text=text):
                card.write_text(text)
                self.snapshot[card] = (card.read_bytes(), 0o600)
                done = self.run_sync()
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("magpie.config.toml", done.stderr)
                self.assertNotIn("fixture-secret", done.stdout + done.stderr)
                self.assert_restored()

    def test_magpie_upgrade_rollback_after_card_replacement(self):
        self.stage_legacy_magpie()
        self.script("mv", f'''import sys, subprocess
result = subprocess.run([{shutil.which("mv")!r}, *sys.argv[1:]])
sys.exit(71 if sys.argv[-1].endswith("/magpie.config.toml") and
         b"mpgate" in open(sys.argv[-1], "rb").read() else result.returncode)
''')
        done = self.run_sync()
        self.assertEqual(done.returncode, 71, done.stderr)
        self.assert_restored()

    def test_unowned_registry_failure_untouched(self):
        path = self.home / 'config.toml'
        original = path.read_bytes()
        for provider in ("kimi", "mpgate"):
            with self.subTest(provider=provider):
                raw = original + f'\n[model_providers.{provider}]\nname="user-owned"\n'.encode()
                path.write_bytes(raw)
                self.snapshot[path] = (raw, 0o640)
                done = self.run_sync()
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("outside managed block: " + provider, done.stderr)
                self.assert_restored()

    def test_first_catalog_replace_failure_rollback(self):
        self.inject('mv',1,after=True); done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    def test_first_card_replace_failure_rollback(self):
        self.inject('mv',2,after=True); done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    def test_later_pair_copy_failure_rollback(self):
        self.inject('install',4); done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    def test_final_verification_failure_rollback(self):
        self.inject('cmp',1); done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    def test_registry_update_then_failure_rollback(self):
        self.script('python3', '''import os,sys,subprocess
r=subprocess.run([os.environ['TEST_PYTHON'],*sys.argv[1:]])
sys.exit(73 if 'sync-codex-providers.py' in sys.argv[1] else r.returncode)
''')
        done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    def test_absent_original_registry_and_pairs_are_removed_on_failure(self):
        path=self.home/'config.toml'; path.unlink(); self.snapshot.pop(path)
        self.inject('mv',4,after=True)
        done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    @unittest.skipUnless(shutil.which('codex'), 'native parser prerequisite missing')
    def test_actual_native_rejection_before_registry_and_pair_mutation(self):
        native=module.run_codex_debug_models()
        guardian=next(m for m in native['models'] if m['slug']=='codex-auto-review')
        guardian['truncation_policy']={'mode':'native-invalid-enum','limit':100}
        (self.root/'native.json').write_text(json.dumps(native))
        real=shutil.which('codex')
        self.script('codex',f'''import json,os,sys,subprocess
from pathlib import Path
if '--bundled' in sys.argv:print(Path(os.environ['TEST_NATIVE']).read_text())
else:sys.exit(subprocess.run([{real!r},*sys.argv[1:]]).returncode)
''')
        done=self.run_sync(); self.assertNotEqual(done.returncode,0)
        self.assertIn('native parser failed',done.stderr)
        self.assertIn('native-invalid-enum',done.stderr)
        print('Actual native staged rejection (synthetic fixture):\n'+done.stderr)
        self.assert_restored()

    def test_backup_failure_before_mutation(self):
        self.inject('cp',1); done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assert_restored()

    def test_restore_failure_retains_backups_and_reports_error(self):
        self.inject('cmp',1); self.inject('cp',5,always_after=True)
        done=self.run_sync(); self.assertNotEqual(done.returncode,0); self.assertIn('rollback failed; backups retained',done.stderr)
        self.assertTrue(list(self.home.glob('.catalog-stage.*/backups/*')))
        self.assertNotIn('Synced codex-agent cards',done.stdout)


if __name__ == '__main__': unittest.main()
