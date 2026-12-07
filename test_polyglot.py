import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from polyglot import Cancelled, LocalEngine, PROTECTED, collect, fingerprint, generate, load_mod


class FakeEngine:
    def translate(self, text):
        return 'Перевод: ' + text


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / '726840'
        self.root.mkdir()
        self.output = self.base / 'patch'
        self.cache = self.base / 'cache.json'

    def tearDown(self):
        self.tmp.cleanup()

    def mod(self, value, modid='123', name='mod.json'):
        p = self.root / modid / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return p

    def run_generate(self, **kwargs):
        return generate(self.root, self.output, engine=FakeEngine(), cache_path=self.cache, log=lambda _: None, **kwargs)

    def test_trailing_comma_does_not_modify_strings_or_source(self):
        p = self.mod({})
        original = '{"speed":{"add":[{"label":"Keep ,} and \\\"quotes\\\"",},],},}'
        p.write_text(original, encoding='utf-8')
        obj, relaxed = load_mod(p)
        self.assertTrue(relaxed)
        self.assertEqual(obj['speed']['add'][0]['label'], 'Keep ,} and "quotes"')
        self.assertEqual(p.read_text(encoding='utf-8'), original)

    def test_existing_translation_and_identifiers_are_preserved(self):
        self.mod({'gameengine': {'add': [{'id': 'DO_NOT_TOUCH', 'label': 'LEVEL_NAME', 'texture': 'icons/test.png'}]},
                  'translation': {'add': [{'locale': 'en', 'messages': {'LEVEL_NAME': 'Level Scrolling'}},
                                          {'locale': 'ru', 'messages': {'LEVEL_NAME': 'Прокрутка уровня'}}]},
                  'theme': {'add': [{'name': 'internal-id', 'label': 'New Theme'}]},
                  'concurrent': {'rename': [{'name': 'Company Name', 'id': '1'}]}})
        pending, report = collect(self.root)
        self.assertEqual(pending, {'New Theme': 'New Theme'})
        self.assertEqual(report['preserved'], 1)

    def test_source_key_collision_is_reported_and_not_written(self):
        for modid, value in [('123', 'Hello'), ('456', 'Goodbye')]:
            self.mod({'translation': {'add': [{'locale': 'en', 'messages': {'SAME_KEY': value}}]}}, modid)
        pending, report = collect(self.root)
        self.assertEqual(pending, {})
        self.assertEqual(len(report['conflicts']), 1)

    def test_existing_english_brand_in_russian_dictionary_is_preserved(self):
        self.mod({'translation': {'add': [{'locale': 'en', 'messages': {'BRAND_NAME': 'TestBrand'}},
                                          {'locale': 'ru', 'messages': {'BRAND_NAME': 'TestBrand'}}]}})
        pending, report = collect(self.root)
        self.assertFalse(pending)
        self.assertEqual(report['preserved'], 1)

    def test_unknown_ids_are_not_translated(self):
        self.mod({'digitalstore': {'add': [{'name': 'UNKNOWN_NAME', 'description': 'Real description'}]}})
        pending, report = collect(self.root)
        self.assertEqual(pending, {'Real description': 'Real description'})
        self.assertEqual(len(report['unresolved_keys']), 1)

    def test_event_buttons_and_reviews_collected(self):
        self.mod({'event': {'add': [{'name': 'New event', 'description': 'New description', 'actions': [{'button': 'Do this'}]}]},
                  'review': {'add': [{'magazine': ['Test magazine'], 'catchphrase_1': ['Great game']}]}})
        pending, _ = collect(self.root)
        self.assertEqual(len(pending), 5)

    def test_generation_cache_and_no_source_mutations(self):
        p = self.mod({'speed': {'add': [{'label': 'Fast speed'}]}})
        before = p.read_bytes()
        self.assertEqual(self.run_generate()['cache_hits'], 0)
        self.assertEqual(self.run_generate()['cache_hits'], 1)
        self.assertEqual(before, p.read_bytes())
        obj = json.loads((self.output / 'mod.json').read_text(encoding='utf-8'))
        self.assertEqual(set(obj), {'translation'})
        self.assertEqual(obj['translation']['add'][0]['locale'], 'ru')
        self.assertFalse((self.output / 'report.json').exists())

    def test_cancel_and_invalid_source_preserve_previous_patch(self):
        p = self.mod({'speed': {'add': [{'label': 'Fast speed'}]}})
        self.run_generate()
        before = (self.output / 'mod.json').read_bytes()
        stop = threading.Event()
        stop.set()
        with self.assertRaises(Cancelled):
            self.run_generate(stop=stop)
        self.assertEqual(before, (self.output / 'mod.json').read_bytes())
        p.write_text('{broken', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.run_generate()
        self.assertEqual(before, (self.output / 'mod.json').read_bytes())

    def test_foreign_output_and_output_inside_sources_rejected(self):
        self.mod({})
        self.output.mkdir()
        (self.output / 'mod.json').write_text('{}')
        with self.assertRaises(ValueError):
            self.run_generate()
        with self.assertRaises(ValueError):
            generate(self.root, self.root / '123', engine=FakeEngine())

    def test_fingerprint_detects_add_change_and_remove(self):
        p = self.mod({'speed': {'add': [{'label': 'Fast speed'}]}})
        first = fingerprint(self.root)
        self.mod({}, modid='456')
        self.assertNotEqual(first, fingerprint(self.root))
        p.write_text('{}')
        second = fingerprint(self.root)
        p.unlink()
        self.assertNotEqual(second, fingerprint(self.root))

    def test_long_literal_key_excluded_with_warning(self):
        self.mod({'event': {'add': [{'description': 'A' * 150}]}})
        pending, report = collect(self.root)
        self.assertFalse(pending)
        self.assertTrue(report['warnings'])

    def test_markup_and_placeholders_preserved_exactly(self):
        # Exercise real segmentation using a deliberately destructive prose translator.
        engine = LocalEngine.__new__(LocalEngine)
        engine.prose = lambda s: s.replace('Hello', 'Привет').replace('Revenue', 'Доход')
        text = '[b]Hello[/b] [player_name], Revenue: %s%%, %0.2f, ${amount}, {0}, https://example.com/a\nNext'
        translated = engine.translate(text)
        self.assertEqual(PROTECTED.findall(text), PROTECTED.findall(translated))
        self.assertIn('[b]Привет[/b]', translated)
        self.assertIn('${amount}', translated)

    def test_model_failure_does_not_replace_patch(self):
        self.mod({'speed': {'add': [{'label': 'Fast speed'}]}})
        self.run_generate()
        before = (self.output / 'mod.json').read_bytes()
        self.mod({'speed': {'add': [{'label': 'Different speed'}]}})
        with patch.object(FakeEngine, 'translate', side_effect=ValueError('model error')):
            with self.assertRaises(ValueError):
                self.run_generate()
        self.assertEqual(before, (self.output / 'mod.json').read_bytes())

    def test_glossary_overrides_machine_translation(self):
        engine = LocalEngine.__new__(LocalEngine)
        engine.glossary = {'Ray Tracing': 'Трассировка лучей'}
        engine.prose = lambda s: self.fail('Model must not run for glossary entries')
        self.assertEqual(engine.translate('Ray Tracing'), 'Трассировка лучей')

    def test_source_change_during_translation_is_not_committed(self):
        p = self.mod({'speed': {'add': [{'label': 'Fast speed'}]}})
        class ChangingEngine:
            def translate(self, text):
                p.write_text('{}')
                return 'Быстро'
        with self.assertRaisesRegex(ValueError, 'changed during'):
            generate(self.root, self.output, engine=ChangingEngine(), cache_path=self.cache, log=lambda _: None)
        self.assertFalse((self.output / 'mod.json').exists())


if __name__ == '__main__':
    unittest.main()
