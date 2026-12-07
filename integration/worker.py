"""Hidden translation worker invoked by the in-game Godot mod; no GUI/server."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import time
from contextlib import contextmanager
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import polyglot as core
from integration.languages import LANGUAGES, MODEL_REV
from integration.multilingual import MultilingualEngine


class ServiceError(ValueError):
    pass


def load_glossary(language):
    merged = {}
    terms = core.HOME / 'terminology.json'
    if not terms.is_file():
        terms = Path(__file__).parent / 'terminology.json'
    if terms.is_file():
        table = json.loads(terms.read_text(encoding='utf-8'))
        values = table.get(language, [])
        if values and len(values) != len(table['keys']):
            raise ValueError('Invalid multilingual terminology table')
        merged.update(zip(table['keys'], values))
    for path in (core.HOME / ('glossary_en_' + language + '.json'),
                 core.DATA / 'native' / ('overrides-' + language + '.json')):
        if path.is_file():
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            if not isinstance(data, dict):
                raise ValueError('Translation dictionary must be an object')
            for key, value in data.items():
                if not isinstance(key, str) or not isinstance(value, str) or not value.strip():
                    raise ValueError('Translation dictionary contains an invalid entry')
                if core.PROTECTED.findall(key) != core.PROTECTED.findall(value):
                    raise ValueError('Translation dictionary changes protected formatting: ' + key)
                merged[key] = value
    return merged


class OnlineEngine(core.LocalEngine):
    """Official anonymous MyMemory GET API, with its published limits."""
    def __init__(self, data_dir, language="ru"):
        self.data_dir = data_dir
        self.language = language
        self.glossary = load_glossary(language)
        self.cache_identity = 'mymemory-v2-' + language + '-' + hashlib.sha256(json.dumps(self.glossary, sort_keys=True).encode()).hexdigest()
        self.last_call = 0.0
        self.requests = 0
        self.characters = 0
        self.usage_path = data_dir / 'online-usage.json'
        self.today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
        try:
            self.usage = json.loads(self.usage_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            self.usage = {}
        if self.usage.get('day') != self.today:
            self.usage = {'day': self.today, 'characters': 0}

    @staticmethod
    def pieces(text):
        # The API accepts one segment, at most 500 UTF-8 bytes. Keep paragraphs
        # and whitespace outside requests, and never submit a bulk document.
        for paragraph in re.split(r'(\r\n|\n|\r)', text):
            if paragraph in ('\r\n', '\n', '\r'):
                yield paragraph, False
                continue
            chunk = ''
            for word in re.findall(r'\S+\s*|\s+', paragraph):
                if len(word.encode('utf-8')) > 450:
                    raise ServiceError('Слишком длинное слово для онлайн-сервиса; выберите офлайн-режим.')
                if chunk and len((chunk + word).encode('utf-8')) > 450:
                    yield chunk, True
                    chunk = ''
                chunk += word
            if chunk:
                yield chunk, True

    def prose(self, text):
        result = []
        for segment, translate in self.pieces(text):
            if not translate or not re.search('[A-Za-z]', segment) or re.fullmatch(r'\d+p|\d+[Kk]|[\d\W]+', segment):
                result.append(segment)
                continue
            left = segment[:len(segment) - len(segment.lstrip())]
            right = segment[len(segment.rstrip()):]
            query = segment.strip()
            if self.usage['characters'] + len(query) > 4800:
                raise ServiceError('Достигнут дневной лимит онлайн-перевода. Продолжите завтра или выберите офлайн.')
            time.sleep(max(0, 1.1 - (time.monotonic() - self.last_call)))
            # Account before the request: failed calls may still count remotely.
            self.usage['characters'] += len(query)
            core.atomic_json(self.usage_path, self.usage)
            url = 'https://api.mymemory.translated.net/get?' + urllib.parse.urlencode({'q': query, 'langpair': 'en|' + LANGUAGES[self.language][2]})
            request = urllib.request.Request(url, headers={'User-Agent': 'CGS-Polyglot/0.3.1 (+keyless game mod translator)'})
            self.last_call = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    body = response.read(1024 * 1024)
                data = json.loads(body)
            except (urllib.error.URLError, OSError, ValueError) as exc:
                raise ServiceError('Онлайн-сервис недоступен. Проверьте интернет или выберите офлайн.') from exc
            if data.get('quotaFinished') or str(data.get('responseStatus')) in ('429', '403'):
                raise ServiceError('Онлайн-сервис сообщил об ограничении запросов. Выберите офлайн или попробуйте позже.')
            if str(data.get('responseStatus')) != '200':
                raise ServiceError('Онлайн-сервис вернул ошибку перевода. Исходные тексты сохранены.')
            value = data.get('responseData', {}).get('translatedText')
            if not isinstance(value, str) or not value.strip():
                raise ServiceError('Онлайн-сервис вернул пустой перевод.')
            self.requests += 1
            self.characters += len(query)
            result.append(left + html.unescape(value).strip() + right)
        return ''.join(result)


@contextmanager
def worker_lock(folder):
    """Serialize cache/quota writes; OS releases the lock after crashes."""
    import msvcrt
    path = core.DATA / 'native/worker.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as handle:
        if path.stat().st_size == 0:
            handle.write(b'0'); handle.flush()
        deadline = time.monotonic() + 240
        while True:
            if (folder / 'cancel').exists():
                raise core.Cancelled()
            try:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise ServiceError('Другой перевод ещё выполняется. Повторите позже.')
                time.sleep(.2)
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def run_job(request_path):
    folder = request_path.resolve().parent
    try:
        with worker_lock(folder):
            _run_job(request_path)
    except core.Cancelled:
        core.atomic_json(folder / 'status.json', {'state': 'cancelled', 'message': 'Перевод остановлен.'})
    except (OSError, ValueError, TypeError) as exc:
        core.atomic_json(folder / 'status.json', {'state': 'error', 'message': str(exc)})


def _run_job(request_path):
    request_path = request_path.resolve()
    job = json.loads(request_path.read_text(encoding='utf-8'))
    if not isinstance(job, dict):
        raise ValueError('Translation request must be an object')
    folder = request_path.parent
    status_path, result_path = folder / 'status.json', folder / 'response.json'
    mode = job.get('mode', 'offline')
    language = job.get('language', 'ru')
    if mode not in ('offline', 'online') or language not in LANGUAGES:
        raise ValueError('Unsupported translation mode or language')
    data_dir = core.DATA / 'native'
    data_dir.mkdir(parents=True, exist_ok=True)

    def status(state, message, **extra):
        if job.get('ui_language') == 'en':
            message = {
                'Читаю установленные моды…': 'Reading installed mods…',
                'Перевожу строки модов…': 'Translating mod text…',
                'Перевод готов и применяется в игре.': 'Translation is ready and active in the game.',
                'Нет включённых модов для перевода.': 'There are no enabled mods to translate.',
                'Перевод остановлен.': 'Translation stopped.',
                'Перевод остановлен. Исходные моды сохранены.': 'Translation stopped. Source mods are unchanged.',
                'Достигнут дневной лимит онлайн-перевода. Продолжите завтра или выберите офлайн.': 'Daily online quota reached. Continue tomorrow or use Offline.',
                'Онлайн-сервис недоступен. Проверьте интернет или выберите офлайн.': 'Online service unavailable. Check your connection or use Offline.',
                'Онлайн-сервис сообщил об ограничении запросов. Выберите офлайн или попробуйте позже.': 'Online service quota exceeded. Use Offline or retry later.',
                'Онлайн-сервис вернул ошибку перевода. Исходные тексты сохранены.': 'Online service error. Original text is retained.',
                'Онлайн-сервис вернул пустой перевод.': 'Online service returned an empty translation.',
                'Steam изменил моды во время перевода. Повторите перевод после обновления.': 'Steam changed the mods. Retry after the update finishes.',
                'Не удалось прочитать моды. Возможно, Steam ещё обновляет файлы. Повторите позже.': 'Could not read mods. Wait for Steam updates and retry.',
                'Не найдены установленные моды City Game Studio.': 'No installed City Game Studio mods found.',
            }.get(message, message)
        core.atomic_json(status_path, dict(state=state, message=message, mode=mode, **extra))

    status('working', 'Читаю установленные моды…', done=0, total=0)
    try:
        source = Path(job['source_root']) if job.get('source_root') else core.find_workshop()
        mod_ids = job.get('mod_ids')
        if mod_ids is not None and (not isinstance(mod_ids, list) or any(not str(x).isdigit() for x in mod_ids)):
            raise ValueError('Invalid selected mod list')
        if not source.is_dir() or mod_ids == []:
            core.atomic_json(result_path, {'version': '0.3.1', 'mode': mode, 'language': language,
                'messages': {}, 'fingerprint': '', 'partial': False,
                'stats': {'mods': 0, 'files': 0, 'preserved': 0, 'source_strings': 0}})
            status('done', 'Нет включённых модов для перевода.', done=0, total=0)
            return
        before = core.fingerprint(source, mod_ids)
        glossary = load_glossary(language)
        pending, report = core.collect(source, native=True, locale=language, reviewed_terms=glossary, mod_ids=mod_ids)
        if report['errors']:
            raise ValueError('Не удалось прочитать моды. Возможно, Steam ещё обновляет файлы. Повторите позже.')
        if not report['files']:
            raise ValueError('Не найдены установленные моды City Game Studio.')
        cache_path = data_dir / ('cache-' + mode + '-' + language + '.json')
        try:
            cache = json.loads(cache_path.read_text(encoding='utf-8'))
            if not isinstance(cache, dict):
                cache = {}
        except (OSError, ValueError):
            cache = {}
        engine = (OnlineEngine(data_dir) if language == 'ru' else OnlineEngine(data_dir, language)) if mode == 'online' else None
        identity = ('offline-' + (core.MODEL_HASH if language == 'ru' else 'm2m-' + MODEL_REV) + '-' + language) if mode == 'offline' else engine.cache_identity
        identity += hashlib.sha256(json.dumps(glossary, sort_keys=True).encode()).hexdigest() + '-native-v3'
        messages, hits, glossary_hits = dict(report.get('authored_messages', {})), 0, 0
        failure = None
        pairs = list(sorted(pending.items()))
        for i, (key, source_text) in enumerate(pairs, 1):
            if (folder / 'cancel').exists():
                status('cancelled', 'Перевод остановлен. Исходные моды сохранены.')
                return
            cache_key = hashlib.sha256((identity + '\0' + source_text).encode('utf-8')).hexdigest()
            translated = cache.get(cache_key)
            if not isinstance(translated, str) or not translated.strip() or core.PROTECTED.findall(translated) != core.PROTECTED.findall(source_text):
                if failure:
                    continue
                try:
                    if language == 'en':
                        translated = source_text
                    elif source_text in glossary:
                        translated = glossary[source_text]
                        glossary_hits += 1
                    elif re.fullmatch(r'\d+p|\d+[Kk]|[\d\W]+', source_text):
                        translated = source_text
                    else:
                        engine = engine or (core.LocalEngine() if language == 'ru' else MultilingualEngine(language, glossary))
                        translated = engine.translate(source_text)
                    if core.PROTECTED.findall(translated) != core.PROTECTED.findall(source_text):
                        raise ValueError('Translation changed protected formatting')
                    cache[cache_key] = translated
                except (ServiceError, ValueError) as exc:
                    failure = str(exc)
                    continue
            else:
                hits += 1
            if (folder / 'cancel').exists():
                status('cancelled', 'Перевод остановлен.')
                return
            messages[key] = translated
            # Resolve already-expanded English strings, not only symbolic keys.
            if source_text != key:
                messages.setdefault(source_text, translated)
            if i % 5 == 0 or i == len(pairs):
                core.atomic_json(cache_path, cache)
                status('working', 'Перевожу строки модов…', done=i, total=len(pairs), mods=len(report['mods']))
        core.atomic_json(cache_path, cache)
        if core.fingerprint(source, mod_ids) != before:
            raise ValueError('Steam изменил моды во время перевода. Повторите перевод после обновления.')
        # Alias already rendered author translations without changing the base
        # game's interface language. Ambiguous aliases are left untouched.
        alias_candidates = {}
        for key, aliases in report.get('source_aliases', {}).items():
            if key in messages:
                for alias in aliases:
                    alias_candidates.setdefault(alias, set()).add(messages[key])
        for alias, values in alias_candidates.items():
            if len(values) == 1:
                messages.setdefault(alias, next(iter(values)))
        result = {'version': '0.3.1', 'mode': mode, 'language': language, 'messages': messages,
                  'stats': {'mods': len(report['mods']), 'files': report['files'], 'preserved': report['preserved'],
                            'source_strings': len(pending), 'translated': len(messages), 'cache_hits': hits,
                            'glossary_hits': glossary_hits, 'provider_requests': getattr(engine, 'requests', 0),
                            'conflicts': len(report['conflicts']), 'unresolved': len(report['unresolved_keys'])},
                  'fingerprint': before, 'partial': bool(failure)}
        core.atomic_json(result_path, result)
        status('partial' if failure else 'done', failure or 'Перевод готов и применяется в игре.',
               done=len(pairs), total=len(pairs), **result['stats'])
    except Exception as exc:
        status('error', str(exc) if isinstance(exc, (ValueError, ServiceError)) else 'Ошибка перевода. Подробности сохранены в журнале мода.')
        (folder / 'error.txt').write_text(repr(exc), encoding='utf-8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--request', type=Path, required=True)
    args = p.parse_args()
    run_job(args.request)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # This is a hidden worker. Surface failures through the mod's status
        # rather than a separate Python traceback window over the game.
        core.DATA.mkdir(parents=True, exist_ok=True)
        (core.DATA / 'worker-startup-error.txt').write_text(repr(exc), encoding='utf-8')
