import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from integration import installer
from integration.worker import OnlineEngine, ServiceError
from integration.worker import run_job
from integration.worker import load_glossary
from integration.languages import LANGUAGES
from integration.multilingual import MultilingualEngine
import polyglot


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.game = self.root / 'game'
        self.game.mkdir()
        (self.game / 'CityGameStudio64.exe').write_bytes(b'UNCHANGED_EXE')
        (self.game / 'data.pck').write_bytes(b'UNCHANGED_PCK')
        self.payload = self.root / 'payload'
        (self.payload / 'Polyglot').mkdir(parents=True)
        for name in ('cgs_polyglot.gd', 'CGS-Polyglot-Worker.exe'):
            (self.payload / 'Polyglot' / name).write_text(name)
        (self.payload / 'Polyglot/ui_locales.json').write_text('{}')

    def tearDown(self):
        self.tmp.cleanup()

    def test_install_update_uninstall_preserves_game_and_other_autoloads(self):
        original = b'[autoload]\nother="*res://other.gd"\n'
        (self.game / 'override.cfg').write_bytes(original)
        installer.install(self.game, self.payload, 'offline')
        installer.install(self.game, self.payload, 'online')
        text = (self.game / 'override.cfg').read_text()
        self.assertEqual(text.count('cgs_polyglot='), 1)
        self.assertIn('other=', text)
        installer.uninstall(self.game)
        self.assertEqual((self.game / 'override.cfg').read_bytes(), original)
        self.assertEqual((self.game / 'CityGameStudio64.exe').read_bytes(), b'UNCHANGED_EXE')
        self.assertEqual((self.game / 'data.pck').read_bytes(), b'UNCHANGED_PCK')

    def test_foreign_mod_directory_is_not_overwritten(self):
        (self.game / 'Polyglot').mkdir()
        (self.game / 'Polyglot' / 'foreign.txt').write_text('keep')
        with self.assertRaises(ValueError):
            installer.install(self.game, self.payload, 'offline')
        self.assertEqual((self.game / 'Polyglot' / 'foreign.txt').read_text(), 'keep')

    def test_uninstall_preserves_user_edits(self):
        installer.install(self.game, self.payload, 'offline')
        override = self.game / 'override.cfg'
        override.write_text(override.read_text() + '\n[display]\nwidth=1600\n')
        edited = self.game / 'Polyglot' / 'cgs_polyglot.gd'
        edited.write_text('user changes')
        installer.uninstall(self.game)
        self.assertIn('width=1600', override.read_text())
        self.assertNotIn('cgs_polyglot=', override.read_text())
        self.assertEqual(edited.read_text(), 'user changes')

    def test_uninstall_manifest_cannot_escape_mod_folder(self):
        installer.install(self.game, self.payload, 'offline')
        state_path = self.game / installer.STATE
        state = json.loads(state_path.read_text())
        state['files']['../data.pck'] = installer.digest(self.game / 'data.pck')
        state_path.write_text(json.dumps(state))
        with self.assertRaises(ValueError):
            installer.uninstall(self.game)
        self.assertEqual((self.game / 'data.pck').read_bytes(), b'UNCHANGED_PCK')
        self.assertTrue((self.game / 'Polyglot/cgs_polyglot.gd').exists())
        self.assertIn('cgs_polyglot=', (self.game / 'override.cfg').read_text())

    def test_upgrade_backs_up_edits_and_does_not_adopt_foreign_files(self):
        installer.install(self.game, self.payload, 'offline')
        edited = self.game / 'Polyglot/cgs_polyglot.gd'
        edited.write_text('my custom version')
        foreign = self.game / 'Polyglot/personal-notes.txt'
        foreign.write_text('my notes')
        installer.install(self.game, self.payload, 'offline')
        backups = list(self.game.glob('CGS-Polyglot-backup-*/cgs_polyglot.gd'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(), 'my custom version')
        installer.uninstall(self.game)
        self.assertEqual(foreign.read_text(), 'my notes')

    def test_upgrade_tampered_inventory_fails_before_copying(self):
        installer.install(self.game, self.payload, 'offline')
        state_path = self.game / installer.STATE
        state = json.loads(state_path.read_text())
        state['files']['../../escape.txt'] = 'bad'
        state_path.write_text(json.dumps(state))
        (self.payload / 'Polyglot/cgs_polyglot.gd').write_text('updated')
        with self.assertRaises(ValueError):
            installer.install(self.game, self.payload, 'offline')
        self.assertEqual((self.game / 'Polyglot/cgs_polyglot.gd').read_text(), 'cgs_polyglot.gd')


class NativeTranslationTests(unittest.TestCase):
    def test_invalid_job_reports_error_without_starting_translation(self):
        for value in ('{broken', '[]', '{"language":"invalid"}'):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                request = base / 'request.json'
                request.write_text(value, encoding='utf-8')
                with patch('integration.worker.core.DATA', base / 'data'), patch('integration.worker.MultilingualEngine') as engine:
                    run_job(request)
                status = json.loads((base / 'status.json').read_text(encoding='utf-8'))
                self.assertEqual(status['state'], 'error')
                engine.assert_not_called()

    def test_oversized_word_after_a_normal_word_never_reaches_model(self):
        engine = MultilingualEngine.__new__(MultilingualEngine)
        engine.target = 'de'
        class Tokenizer:
            def encode(self, text, **kwargs):
                return list(text)
        engine.tokenizer = Tokenizer()
        with self.assertRaisesRegex(ValueError, 'word exceeds'):
            engine.prose('Hello ' + 'x' * 381)

    def test_ui_catalog_is_complete_for_every_game_locale(self):
        catalog = json.loads((Path(__file__).parent / 'ui_locales.json').read_text(encoding='utf-8'))
        self.assertEqual(set(catalog['languages']), set(LANGUAGES))
        for language, values in catalog['languages'].items():
            self.assertEqual(len(values), len(catalog['keys']), language)
            self.assertTrue(all(isinstance(value, str) and value.strip() for value in values), language)
            self.assertEqual(len(catalog['language_names'][language]), len(LANGUAGES))
            stats = values[catalog['keys'].index('stats')]
            self.assertEqual(set(polyglot.PROTECTED.findall(stats)), {'{mods}', '{new}', '{kept}'})
        self.assertTrue(set(catalog['source_ids'].values()).issubset(catalog['keys']))

    def test_multilingual_technical_terms_keep_formatting(self):
        for language in LANGUAGES:
            glossary = load_glossary(language)
            if language != 'en':
                self.assertIn('Ray Tracing', glossary)
                self.assertTrue(glossary['Ray Tracing'].strip())
            for source, translated in glossary.items():
                self.assertEqual(polyglot.PROTECTED.findall(source), polyglot.PROTECTED.findall(translated))
    def test_target_locale_and_reviewed_technology_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'mod.json').write_text(json.dumps({
                'gameengine': {'add': [{'label': 'TECH_NAME'}]},
                'translation': {'add': [
                    {'locale': 'en', 'messages': {'TECH_NAME': 'Ray Tracing', 'BRAND_NAME': 'Example Corp'}},
                    {'locale': 'ru', 'messages': {'TECH_NAME': 'Wrong term', 'BRAND_NAME': 'Example Corp'}},
                    {'locale': 'fr', 'messages': {'TECH_NAME': 'French author term'}}]}}))
            pending, report = polyglot.collect(root, native=True, locale='ru', reviewed_terms={'Ray Tracing': 'Correct term'})
            self.assertEqual(pending['TECH_NAME'], 'Ray Tracing')
            self.assertNotIn('BRAND_NAME', pending)
            self.assertIn('Wrong term', report['source_aliases']['TECH_NAME'])
            french, report = polyglot.collect(root, native=True, locale='fr')
            self.assertNotIn('TECH_NAME', french)
            self.assertEqual(report['authored_messages']['TECH_NAME'], 'French author term')

    def test_disabled_mods_do_not_affect_strings_or_fingerprint(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('101', '202'):
                (root / name).mkdir()
                (root / name / 'mod.json').write_text(json.dumps({'speed': {'add': [{'label': 'Label ' + name}]}}))
            pending, report = polyglot.collect(root, native=True, mod_ids=['101'])
            self.assertEqual(set(pending), {'Label 101'})
            before = polyglot.fingerprint(root, ['101'])
            (root / '202/mod.json').write_text('{}')
            self.assertEqual(polyglot.fingerprint(root, ['101']), before)
            self.assertEqual(polyglot.collect(root, native=True, mod_ids=[])[0], {})

    def test_english_target_never_calls_a_provider(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'mods'; source.mkdir()
            (source / 'mod.json').write_text(json.dumps({'speed': {'add': [{'label': 'A useful feature'}]}}))
            request = base / 'request.json'
            request.write_text(json.dumps({'source_root': str(source), 'language': 'en', 'mode': 'offline'}))
            with patch('integration.worker.core.DATA', base / 'data'), patch('integration.worker.MultilingualEngine', side_effect=AssertionError('No model needed')):
                run_job(request)
            response = json.loads((base / 'response.json').read_text())
            self.assertEqual(response['messages']['A useful feature'], 'A useful feature')

    def test_brand_names_are_protected_without_a_target_translation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'mod.json').write_text(json.dumps({
                'concurrent': {'add': [{'name': 'BRAND_LABEL'}]},
                'gameengine': {'add': [{'label': 'Ray Tracing'}]},
                'translation': {'add': [{'locale': 'en', 'messages': {'BRAND_LABEL': 'Example Games'}}]}}))
            pending, report = polyglot.collect(root, native=True, locale='ja')
            self.assertNotIn('BRAND_LABEL', pending)
            self.assertEqual(report['authored_messages']['BRAND_LABEL'], 'Example Games')
            self.assertIn('Ray Tracing', pending)

    def test_native_runtime_supports_long_descriptions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            text = 'A new feature improves the game experience. ' * 5
            (root / 'mod.json').write_text(json.dumps({'digitalstore': {'add': [{'description': text}]}}))
            limited, _ = polyglot.collect(root)
            native, _ = polyglot.collect(root, native=True)
            self.assertNotIn(text, limited)
            self.assertEqual(native[text], text)

    def test_online_segments_obey_utf8_limit_and_paragraph_boundaries(self):
        text = ('A technology improves graphics. ' * 25) + '\n' + ('A game has a new feature. ' * 15)
        chunks = list(OnlineEngine.pieces(text))
        self.assertEqual(''.join(s for s, _ in chunks), text)
        self.assertTrue(all(len(s.encode()) <= 450 for s, translate in chunks if translate))
        self.assertIn(('\n', False), chunks)

    def test_online_quota_is_enforced_before_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = OnlineEngine(Path(tmp))
            engine.usage['characters'] = 4800
            with patch('urllib.request.urlopen') as network:
                with self.assertRaises(ServiceError):
                    engine.prose('Please translate this sentence.')
                network.assert_not_called()

    def test_numeric_resolution_stays_local(self):
        with tempfile.TemporaryDirectory() as tmp:
            engine = OnlineEngine(Path(tmp))
            with patch('urllib.request.urlopen') as network:
                self.assertEqual(engine.prose('1080p'), '1080p')
                network.assert_not_called()

    def test_online_failure_keeps_previously_cached_translations(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / 'source'
            source.mkdir()
            mod = source / 'mod.json'
            mod.write_text(json.dumps({'speed': {'add': [{'label': 'Original technology label'}]}}))
            job = base / 'job'
            job.mkdir()
            request = job / 'request.json'
            request.write_text(json.dumps({'source_root': str(source), 'mode': 'online', 'language': 'ru'}))
            class FakeOnline:
                cache_identity = 'stable-test-provider'
                requests = 0
                def __init__(self, _):
                    pass
                def translate(self, text):
                    if text == 'A new label':
                        raise ServiceError('Provider quota')
                    return 'Перевод: ' + text
            with patch('integration.worker.core.DATA', base / 'data'), patch('integration.worker.OnlineEngine', FakeOnline):
                run_job(request)
                mod.write_text(json.dumps({'speed': {'add': [{'label': 'A new label'}, {'label': 'Original technology label'}]}}))
                run_job(request)
            response = json.loads((job / 'response.json').read_text(encoding='utf-8'))
            self.assertTrue(response['partial'])
            self.assertEqual(response['messages']['Original technology label'], 'Перевод: Original technology label')


if __name__ == '__main__':
    unittest.main()
