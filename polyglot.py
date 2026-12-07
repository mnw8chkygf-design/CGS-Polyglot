"""CGS Polyglot: local English-to-Russian translation patch generator. MIT."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import sys
import threading
import time

VERSION = "0.1.0"
HOME = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
DATA = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "CGSPolyglot"
LOCALE = "ru"
MODEL_REL = "opus-mt-en-ru-int8"
MODEL_HASH = "opus-mt-en-ru-bb09c99d180016eac6819df3dae68edb1690fdee-int8"
PROTECTED = re.compile(
    r"https?://[^\s\[\]<>]+|\[[^\]\r\n]+\]|</?[^>\r\n]+>|"
    r"\$\{[^{}\r\n]*\}|\{[^{}\r\n]*\}|"
    r"%(?:\d+\$)?[-+#0 ]*(?:\d+|\*)?(?:\.(?:\d+|\*))?[sdifouxXeEgGc]|%%|"
    r"\\[nrt]|\r\n|\n|\r"
)
KEY = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")


class Cancelled(Exception):
    pass


class SourceChanged(ValueError):
    pass


def atomic_json(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temp.replace(path)


def load_mod(path: Path):
    """Godot accepts trailing commas; remove only commas outside JSON strings."""
    text = path.read_text(encoding="utf-8-sig")
    try:
        obj = json.loads(text)
        relaxed = False
    except json.JSONDecodeError:
        chars = list(text)
        quoted = escaped = False
        for i, ch in enumerate(text):
            if quoted:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    quoted = False
            elif ch == '"':
                quoted = True
            elif ch == ',':
                j = i + 1
                while j < len(text) and text[j].isspace():
                    j += 1
                if j < len(text) and text[j] in '}]':
                    chars[i] = ' '
        obj = json.loads(''.join(chars))
        relaxed = True
    if not isinstance(obj, dict):
        raise ValueError("Root must be a JSON object")
    return obj, relaxed


def mod_files(root: Path, mod_ids=None):
    """Workshop root: numeric item directories. Local folder: root-level JSON."""
    if not root.is_dir():
        raise ValueError(f"Folder does not exist: {root}")
    dirs = sorted(p for p in root.iterdir() if p.is_dir() and p.name.isdigit())
    if mod_ids is not None:
        allowed = {str(x) for x in mod_ids}
        dirs = [p for p in dirs if p.name in allowed]
        return [p for d in dirs for p in sorted(d.glob('*.json')) if p.is_file() and not p.is_symlink()]
    files = [p for d in dirs for p in sorted(d.glob('*.json'))] if dirs else sorted(root.glob('*.json'))
    return [p for p in files if p.is_file() and not p.is_symlink()]


def fingerprint(root: Path, mod_ids=None):
    h = hashlib.sha256()
    for p in mod_files(root, mod_ids):
        h.update(str(p.relative_to(root)).encode('utf-8'))
        h.update(p.read_bytes())
    return h.hexdigest()


def literal_fields(obj):
    """Only documented localizable fields, never ids, asset paths or company names."""
    scalar = {
        "theme": ("label",), "gameengine": ("label",), "digitalstore": ("name", "description"),
        "event": ("name", "description"), "difficulty": ("label",),
        "mapsize": ("label",), "speed": ("label",),
    }
    for section, fields in scalar.items():
        container = obj.get(section, {})
        if not isinstance(container, dict):
            continue
        for item in container.get('add', []):
            if not isinstance(item, dict):
                continue
            for field in fields:
                value = item.get(field)
                if isinstance(value, str) and value.strip():
                    yield value
            if section == 'event':
                for action in item.get('actions', []):
                    if isinstance(action, dict) and isinstance(action.get('button'), str):
                        yield action['button']
    review = obj.get('review', {})
    if isinstance(review, dict):
        for item in review.get('add', []):
            if isinstance(item, dict):
                for field, values in item.items():
                    if field == 'magazine' or field.startswith('catchphrase_'):
                        if isinstance(values, list):
                            yield from (v for v in values if isinstance(v, str) and v.strip())


def collect(root: Path, native=False, locale=None, reviewed_terms=None, mod_ids=None):
    locale = locale or LOCALE
    reviewed_terms = reviewed_terms or {}
    technology_keys = set()
    proper_name_values = {}
    candidates = {}
    target_values = {}
    aliases = {}
    sources = {}
    report = {"version": VERSION, "mods": [], "files": 0, "warnings": [], "errors": [], "conflicts": [], "unresolved_keys": []}
    files = mod_files(root, mod_ids)
    for p in files:
        report['files'] += 1
        modid = p.parent.name
        if modid not in report['mods']:
            report['mods'].append(modid)
        try:
            obj, relaxed = load_mod(p)
            if relaxed:
                report['warnings'].append(f"{p.name}: trailing commas accepted")
            langs = obj.get('translation', {})
            langs = langs.get('add', []) if isinstance(langs, dict) else []
            english, target = {}, {}
            for lang in langs:
                if not isinstance(lang, dict) or not isinstance(lang.get('messages'), dict):
                    continue
                messages = {k: v for k, v in lang['messages'].items() if isinstance(k, str) and isinstance(v, str) and v.strip()}
                for k, v in messages.items():
                    aliases.setdefault(k, set()).add(v)
                if lang.get('locale') == 'en':
                    english.update(messages)
                if lang.get('locale') == locale:
                    target.update(messages)
            for key, val in target.items():
                target_values.setdefault(key, set()).add(val)
            engine_section = obj.get('gameengine', {})
            if isinstance(engine_section, dict):
                technology_keys.update(item['label'] for item in engine_section.get('add', [])
                                       if isinstance(item, dict) and isinstance(item.get('label'), str))
            # These identifiers are translated in author dictionaries too, but
            # machine translation must not turn company/product names into prose.
            def protect_names(value):
                if isinstance(value, dict):
                    for field, child in value.items():
                        if field in ('name', 'label', 'title') and isinstance(child, str):
                            proper_name_values[child] = english.get(child, child)
                        elif isinstance(child, (dict, list)):
                            protect_names(child)
                elif isinstance(value, list):
                    for child in value:
                        protect_names(child)
            for section in ('platform', 'manufacturer', 'concurrent', 'concurrentgame', 'indie', 'recruitment', 'customplatform'):
                protect_names(obj.get(section, {}))
            pairs = dict(english)
            for value in literal_fields(obj):
                if value in english:
                    pairs[value] = english[value]
                elif KEY.fullmatch(value):
                    if value not in target:
                        report['unresolved_keys'].append({"file": str(p.relative_to(root)), "key": value})
                else:
                    pairs[value] = value
            for key, val in pairs.items():
                if len(key) > 128 and not native:
                    report['warnings'].append(f"Key exceeds game limit of 128 characters: {key[:60]}")
                    continue
                if not re.search('[A-Za-z]', val) or re.search('[\u0400-\u04ff]', val):
                    continue
                if KEY.fullmatch(val):
                    report['unresolved_keys'].append({"file": str(p.relative_to(root)), "key": val})
                    continue
                candidates.setdefault(key, set()).add(val)
                sources.setdefault(key, []).append(str(p.relative_to(root)))
        except (ValueError, OSError, TypeError, AttributeError) as e:
            report['errors'].append({"file": str(p.relative_to(root)), "error": str(e)})
    pending, preserved = {}, 0
    for key, vals in candidates.items():
        if key in proper_name_values:
            continue
        if len(vals) != 1:
            report['conflicts'].append({"key": key, "sources": sources[key]})
            continue
        val = next(iter(vals))
        existing = target_values.get(key, set())
        # An intentional Russian entry may keep an English brand or acronym.
        # Its presence, even when identical to English, is the author's choice.
        if existing and not (key in technology_keys and val in reviewed_terms):
            preserved += 1
            continue
        pending[key] = val
    report['authored_messages'] = {k: next(iter(v)) for k, v in target_values.items() if len(v) == 1}
    for key, value in proper_name_values.items():
        if key in candidates:
            report['authored_messages'].setdefault(key, value)
    report['source_aliases'] = {k: sorted(v) for k, v in aliases.items()}
    report.update(candidates=len(candidates), preserved=preserved, pending=len(pending))
    return pending, report


class LocalEngine:
    def __init__(self, model: Path | None = None):
        import ctranslate2
        import sentencepiece
        self.path = model or HOME / 'models' / MODEL_REL
        if not (self.path / 'model.bin').is_file():
            raise ValueError("Offline model missing. Keep the models folder beside the application.")
        self.tokenizer = sentencepiece.SentencePieceProcessor(model_proto=(self.path / 'source.spm').read_bytes())
        self.target_tokenizer = sentencepiece.SentencePieceProcessor(model_proto=(self.path / 'target.spm').read_bytes())
        # Windows native libraries may not support Cyrillic paths. Memory loading does.
        files = {p.name: p.read_bytes() for p in self.path.iterdir() if p.name in ('model.bin', 'config.json', 'shared_vocabulary.json', 'source_vocabulary.json', 'target_vocabulary.json')}
        # A single Ruy worker avoids Windows TLS teardown deadlocks in nested
        # native thread pools, and is sufficient for short mod text strings.
        self.translator = ctranslate2.Translator(MODEL_HASH, files=files, device='cpu', compute_type='int8', inter_threads=1, intra_threads=1)
        glossary_file = HOME / 'glossary_en_ru.json'
        glossary_bytes = glossary_file.read_bytes() if glossary_file.exists() else b'{}'
        glossary = json.loads(glossary_bytes)
        if not isinstance(glossary, dict):
            raise ValueError('Glossary must be an object with English: Russian entries')
        self.glossary = {k: v for k, v in glossary.items() if isinstance(k, str) and isinstance(v, str) and v.strip() and PROTECTED.findall(k) == PROTECTED.findall(v)}
        self.cache_identity = hashlib.sha256(glossary_bytes).hexdigest()

    def prose(self, text: str):
        if not text.strip() or not re.search('[A-Za-z]', text):
            return text
        left = text[:len(text) - len(text.lstrip())]
        right = text[len(text.rstrip()):]
        core = text.strip()
        # Sentence boundaries are kept; tokens are never silently truncated.
        sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', core)
        translated = []
        for sentence in sentences:
            pieces = self.tokenizer.encode(sentence, out_type=str)
            if len(pieces) > 448:
                # Long text is split on word boundaries, then translated in full.
                words, chunks, chunk = sentence.split(), [], []
                for word in words:
                    if len(self.tokenizer.encode(' '.join(chunk + [word]))) > 448:
                        if not chunk:
                            raise ValueError('Single word exceeds model input limit')
                        chunks.append(' '.join(chunk))
                        chunk = []
                    chunk.append(word)
                if chunk:
                    chunks.append(' '.join(chunk))
                translated.append(' '.join(self.prose(x).strip() for x in chunks))
                continue
            # Marian's tokenizer appends EOS; raw SentencePiece does not.
            result = self.translator.translate_batch([pieces + ['</s>']], beam_size=4, max_input_length=0, max_decoding_length=510)[0]
            tokens = result.hypotheses[0]
            if len(tokens) >= 510:
                raise ValueError('Translation exceeded output limit')
            value = self.target_tokenizer.decode(tokens).strip()
            if not value:
                raise ValueError('Empty translation')
            translated.append(value)
        return left + ' '.join(translated) + right

    def translate(self, text: str):
        if text in getattr(self, 'glossary', {}):
            return self.glossary[text]
        # Prefer a whole sentence for grammatical context when the model keeps
        # every parameter unchanged. Otherwise use strict protected fragments.
        protected = PROTECTED.findall(text)
        if protected:
            whole = self.prose(text)
            if PROTECTED.findall(whole) == protected:
                return whole
        result, start = [], 0
        for match in PROTECTED.finditer(text):
            result += [self.prose(text[start:match.start()]), match.group()]
            start = match.end()
        result.append(self.prose(text[start:]))
        translated = ''.join(result)
        if PROTECTED.findall(text) != PROTECTED.findall(translated):
            raise ValueError('Formatting validation failed')
        return translated


def generate(root: Path, output: Path, log=print, stop=None, engine=None, cache_path=None):
    root, output = root.resolve(), output.resolve()
    if output == root or root in output.parents:
        raise ValueError('Output must be outside the source mods folder')
    # Own marker prevents replacing unrelated mod.json files.
    marker = output / '.cgs-polyglot'
    if (output / 'mod.json').exists() and not marker.exists():
        raise ValueError('Output contains an unrelated mod.json; choose an empty folder')
    source_fingerprint = fingerprint(root)
    pending, report = collect(root)
    if report['errors']:
        raise ValueError('Source read errors; previous patch preserved. ' + str(report['errors']))
    log(f"Mods: {len(report['mods'])}; JSON files: {report['files']}; existing Russian: {report['preserved']}; to translate: {len(pending)}")
    if not report['files']:
        raise ValueError('No mod JSON files found')
    cache_path = cache_path or DATA / 'cache-en-ru.json'
    try:
        cache = json.loads(cache_path.read_text(encoding='utf-8'))
        if not isinstance(cache, dict):
            cache = {}
    except (ValueError, OSError):
        cache = {}
    messages, hits = {}, 0
    engine = engine or (LocalEngine() if pending else None)
    try:
        for i, (key, text) in enumerate(sorted(pending.items()), 1):
            if stop and stop.is_set():
                raise Cancelled()
            cache_key = hashlib.sha256((MODEL_HASH + '\0safe-fragments-v3\0' + getattr(engine, 'cache_identity', '') + '\0' + text).encode('utf-8')).hexdigest()
            value = cache.get(cache_key)
            if not isinstance(value, str) or not value.strip() or PROTECTED.findall(value) != PROTECTED.findall(text):
                value = engine.translate(text)
                cache[cache_key] = value
            else:
                hits += 1
            messages[key] = value
            if i % 10 == 0 or i == len(pending):
                log(f"Translated {i}/{len(pending)}")
                atomic_json(cache_path, cache)
    finally:
        atomic_json(cache_path, cache)
    if stop and stop.is_set():
        raise Cancelled()
    if fingerprint(root) != source_fingerprint:
        raise SourceChanged('Source mods changed during translation; rerun after Steam finishes updating')
    output.mkdir(parents=True, exist_ok=True)
    marker.write_text(VERSION, encoding='utf-8')
    patch = {"translation": {"add": [{"name": "Русский", "locale": LOCALE, "messages": messages}]}}
    atomic_json(output / 'mod.json', patch)
    report.update(generated=len(messages), cache_hits=hits, source_fingerprint=source_fingerprint)
    # Report and provenance stay outside the Workshop mod to avoid the game's JSON loader.
    atomic_json(output.parent / (output.name + '-report.json'), report)
    log(f"Ready: {output / 'mod.json'}; {len(messages)} messages; cached: {hits}")
    return report


def find_workshop():
    steam = Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)')) / 'Steam'
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            steam = Path(winreg.QueryValueEx(k, 'SteamPath')[0])
    except (ImportError, OSError):
        pass
    libraries = [steam]
    try:
        vdf = (steam / 'steamapps' / 'libraryfolders.vdf').read_text(encoding='utf-8')
        libraries += [Path(x.replace('\\\\', '\\')) for x in re.findall(r'"path"\s*"([^"]+)"', vdf)]
    except OSError:
        pass
    for lib in libraries:
        root = lib / 'steamapps' / 'workshop' / 'content' / '726840'
        if root.is_dir():
            return root
    return steam / 'steamapps' / 'workshop' / 'content' / '726840'


def gui():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText
    app = tk.Tk()
    app.title('CGS Polyglot — перевод модов без ключей')
    app.geometry('880x610')
    app.minsize(720, 520)
    root = tk.StringVar(value=str(find_workshop()))
    output = tk.StringVar(value=str(Path.home() / 'Documents' / 'CGS Polyglot' / 'WorkshopPatch'))
    watch = tk.BooleanVar(value=False)
    status = tk.StringVar(value='Готов к работе. Перевод English → Русский, полностью на вашем ПК.')
    outer = ttk.Frame(app, padding=20)
    outer.pack(fill='both', expand=True)
    ttk.Label(outer, text='CGS Polyglot', font=('Segoe UI', 23, 'bold')).pack(anchor='w')
    ttk.Label(outer, text='Автоперевод текстов модов City Game Studio · English → Русский').pack(anchor='w', pady=(0, 18))
    for title, var in [('Папка скачанных модов (Workshop / content / 726840)', root), ('Папка создаваемого мода', output)]:
        ttk.Label(outer, text=title).pack(anchor='w')
        row = ttk.Frame(outer)
        row.pack(fill='x', pady=(4, 12))
        ttk.Entry(row, textvariable=var).pack(side='left', fill='x', expand=True)
        def browse(v=var):
            p = filedialog.askdirectory(initialdir=v.get())
            if p:
                v.set(p)
        ttk.Button(row, text='Выбрать…', command=browse).pack(side='right', padx=(8, 0))
    ttk.Checkbutton(outer, text='Следить за обновлениями модов каждые 30 секунд, пока открыто это окно', variable=watch).pack(anchor='w')
    ttk.Label(outer, text='Сохраняет готовые русские переводы. Не меняет исходные моды.\nСозданный mod.json нужно импортировать в игре; после обновления — импортировать повторно.', wraplength=810).pack(anchor='w', pady=10)
    controls = ttk.Frame(outer)
    controls.pack(fill='x', pady=(0, 10))
    logbox = ScrolledText(outer, height=10, font=('Consolas', 10), state='disabled')
    logbox.pack(fill='both', expand=True)
    ttk.Label(outer, textvariable=status, wraplength=810).pack(anchor='w', pady=(10, 0))
    events = queue.Queue()
    stop = threading.Event()
    active = [False]
    worker = [None]

    def write(s):
        events.put(('log', str(s)))

    def start():
        if active[0]:
            return
        src, dst, watching = Path(root.get()), Path(output.get()), watch.get()
        active[0] = True
        stop.clear()
        run.config(state='disabled')
        status.set('Перевожу… Первый запуск может занять несколько минут.')
        def work():
            try:
                engine, previous = None, None
                while not stop.is_set():
                    current = fingerprint(src)
                    if current != previous:
                        engine = engine or LocalEngine()
                        try:
                            report = generate(src, dst, log=write, stop=stop, engine=engine)
                        except (ValueError, OSError) as e:
                            if not watching:
                                raise
                            write(f'Waiting for stable source files: {e}')
                            if stop.wait(30):
                                break
                            continue
                        previous = report['source_fingerprint']
                        events.put(('ready', f"Готово: {report['generated']} строк. Импортируйте папку мода в игре."))
                    if not watching or stop.wait(30):
                        break
            except Cancelled:
                events.put(('status', 'Остановлено. Предыдущий мод сохранён.'))
            except Exception as e:
                write(f'ERROR: {e}')
                events.put(('status', 'Ошибка. Подробности в журнале выше.'))
            finally:
                events.put(('done', ''))
        worker[0] = threading.Thread(target=work, daemon=False)
        worker[0].start()

    def open_output():
        p = Path(output.get())
        if p.is_dir():
            os.startfile(p)
        else:
            messagebox.showinfo('CGS Polyglot', 'Сначала создайте перевод.')

    run = ttk.Button(controls, text='Перевести моды', command=start)
    run.pack(side='left')
    ttk.Button(controls, text='Остановить', command=stop.set).pack(side='left', padx=8)
    ttk.Button(controls, text='Открыть результат', command=open_output).pack(side='right')

    def pump():
        while not events.empty():
            kind, value = events.get()
            if kind == 'log':
                logbox.config(state='normal')
                logbox.insert('end', value + '\n')
                logbox.see('end')
                logbox.config(state='disabled')
            elif kind == 'done':
                active[0] = False
                run.config(state='normal')
            else:
                status.set(value)
        app.after(100, pump)

    def close():
        stop.set()
        if active[0]:
            status.set('Завершаю текущую строку и сохраняю кэш…')
            app.after(200, close)
        else:
            app.destroy()
    app.protocol('WM_DELETE_WINDOW', close)
    pump()
    app.mainloop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scan', type=Path, help='Read-only scan of Workshop content/726840 or a local mod folder')
    parser.add_argument('--translate', type=Path, help='Generate Russian patch from this folder')
    parser.add_argument('--output', type=Path, default=HOME / 'output' / 'WorkshopPatch')
    parser.add_argument('--watch', action='store_true', help='Watch source changes every 30 seconds')
    args = parser.parse_args()
    if args.scan:
        _, report = collect(args.scan)
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return 1 if report['errors'] else 0
    if args.translate:
        engine, previous = None, None
        try:
            while True:
                now = fingerprint(args.translate)
                if now != previous:
                    engine = engine or LocalEngine()
                    try:
                        report = generate(args.translate, args.output, engine=engine)
                    except (ValueError, OSError) as e:
                        if not args.watch:
                            raise
                        print(f'Waiting for stable source files: {e}', flush=True)
                        time.sleep(30)
                        continue
                    previous = report['source_fingerprint']
                if not args.watch:
                    break
                time.sleep(30)
        except KeyboardInterrupt:
            return 0
        return 0
    gui()
    return 0


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        if getattr(sys, 'frozen', False) and sys.stdout is None:
            import tkinter.messagebox
            tkinter.messagebox.showerror('CGS Polyglot', str(exc))
        else:
            raise
