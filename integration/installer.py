"""One-time installer for the native CGS mod. No game executable/PCK patching."""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import datetime

VERSION = '0.3.1'
HOME = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent
STATE = 'CGS-Polyglot-install.json'
BLOCK = '; CGS_POLYGLOT_BEGIN\n[autoload]\ncgs_polyglot="*res://Polyglot/cgs_polyglot.gd"\n; CGS_POLYGLOT_END\n'
PATTERN = re.compile(r'(?m)^; CGS_POLYGLOT_BEGIN\r?\n.*?^; CGS_POLYGLOT_END\r?\n?', re.S)

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def find_game():
    steam = Path(os.environ.get('PROGRAMFILES(X86)', 'C:/Program Files (x86)')) / 'Steam'
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam') as k:
            steam = Path(winreg.QueryValueEx(k, 'SteamPath')[0])
    except (OSError, ImportError):
        pass
    libraries = [steam]
    try:
        vdf = (steam / 'steamapps/libraryfolders.vdf').read_text(encoding='utf-8')
        libraries += [Path(p.replace('\\\\', '\\')) for p in re.findall(r'"path"\s*"([^"]+)"', vdf)]
    except OSError:
        pass
    for library in libraries:
        game = library / 'steamapps/common/City Game Studio'
        if (game / 'CityGameStudio64.exe').is_file():
            return game
    return steam / 'steamapps/common/City Game Studio'

def validate_game(game):
    game = game.resolve()
    if not (game / 'CityGameStudio64.exe').is_file() or not (game / 'data.pck').is_file():
        raise ValueError('Выберите папку City Game Studio, содержащую CityGameStudio64.exe и data.pck.')
    return game

def install(game, payload, edition):
    game = validate_game(game)
    source = payload.resolve() / 'Polyglot'
    if not all((source / name).is_file() for name in ('cgs_polyglot.gd', 'CGS-Polyglot-Worker.exe', 'ui_locales.json')):
        raise ValueError('Неполный архив мода. Полностью распакуйте архив и запустите установщик из его папки.')
    state_file = game / STATE
    override = game / 'override.cfg'
    if state_file.exists():
        state = json.loads(state_file.read_text(encoding='utf-8'))
        if state.get('product') != 'CGS-Polyglot':
            raise ValueError('Конфликт установочного файла.')
    else:
        if (game / 'Polyglot').exists():
            raise ValueError('Папка Polyglot уже существует и не принадлежит этому установщику. Сохраните её отдельно.')
        original = override.read_bytes() if override.exists() else None
        if original and b'cgs_polyglot=' in original:
            raise ValueError('Обнаружена другая установка Polyglot. Сначала удалите её штатным способом.')
        state = {'product': 'CGS-Polyglot', 'original_override': base64.b64encode(original).decode() if original is not None else None, 'files': {}}
    text = override.read_text(encoding='utf-8-sig') if override.exists() else ''
    text = PATTERN.sub('', text)
    merged = text.rstrip() + ('\n\n' if text.strip() else '') + BLOCK
    target = game / 'Polyglot'
    if target.is_symlink() or target.resolve().parent != game:
        raise ValueError('Папка мода должна находиться непосредственно в папке игры и не быть ссылкой.')
    # Validate the entire previous inventory and every destination before copying.
    for rel in state.get('files', {}):
        if not (target / rel).resolve().is_relative_to(target.resolve()):
            raise ValueError('Некорректный путь в манифесте установки.')
    incoming = [p for p in source.rglob('*') if p.is_file()]
    if not (target / 'edition.txt').resolve().is_relative_to(target.resolve()):
        raise ValueError('Папка назначения содержит недопустимую ссылку.')
    for p in incoming:
        if p.is_symlink() or not p.resolve().is_relative_to(source):
            raise ValueError('Архив содержит недопустимую ссылку.')
        dest = target / p.relative_to(source)
        if not dest.resolve().is_relative_to(target.resolve()):
            raise ValueError('Папка назначения содержит недопустимую ссылку.')
    # Keep user edits before updating owned files. Never adopt unrelated files
    # into the uninstall inventory merely because they are in our directory.
    stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup = game / ('CGS-Polyglot-backup-' + stamp)
    for p in incoming:
        rel = p.relative_to(source).as_posix()
        dest = target / rel
        if dest.is_file() and digest(dest) != state.get('files', {}).get(rel):
            saved = backup / rel
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dest, saved)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, dest)
        state['files'][rel] = digest(dest)
    (target / 'edition.txt').write_text(edition + '\n', encoding='utf-8')
    state['files']['edition.txt'] = digest(target / 'edition.txt')
    override.write_text(merged, encoding='utf-8')
    state.update(version=VERSION, edition=edition, active=True, installed_override_sha256=digest(override))
    state_file.write_text(json.dumps(state, indent=2), encoding='utf-8')
    return f'Мод установлен. Запустите City Game Studio через Steam и нажмите «Перевод модов» в меню игры.'

def uninstall(game):
    game = validate_game(game)
    state_file, override = game / STATE, game / 'override.cfg'
    state = json.loads(state_file.read_text(encoding='utf-8'))
    if state.get('product') != 'CGS-Polyglot':
        raise ValueError('Не найдена установка CGS Polyglot.')
    target = (game / 'Polyglot').resolve()
    if (game / 'Polyglot').is_symlink() or target.parent != game:
        raise ValueError('Некорректная папка установки мода.')
    # Validate the entire inventory before restoring/removing anything.
    paths = []
    for rel, expected in state.get('files', {}).items():
        p = (target / rel).resolve()
        if not p.is_relative_to(target):
            raise ValueError('Некорректный путь в манифесте установки.')
        paths.append((p, expected))
    if override.exists():
        if digest(override) == state.get('installed_override_sha256'):
            original = state.get('original_override')
            override.write_bytes(base64.b64decode(original) if original is not None else b'')
        else:
            override.write_text(PATTERN.sub('', override.read_text(encoding='utf-8-sig')), encoding='utf-8')
    preserved = 0
    for p, expected in paths:
        if p.is_file():
            if digest(p) == expected:
                p.unlink()
            else:
                preserved += 1
    # Only empty directories inside our verified mod directory are removed.
    if target.is_dir():
        for p in sorted(target.rglob('*'), key=lambda p: len(p.parts), reverse=True):
            if p.is_dir() and not p.is_symlink() and not any(p.iterdir()):
                p.rmdir()
        if not any(target.iterdir()):
            target.rmdir()
    state['active'] = False
    state_file.write_text(json.dumps(state, indent=2), encoding='utf-8')
    return f'Мод отключён и его неизменённые файлы удалены. Сохранено изменённых файлов: {preserved}. Сохранения игры и кэш перевода сохранены.'

def game_running():
    tasklist = str(Path(os.environ.get('SystemRoot', 'C:/Windows')) / 'System32/tasklist.exe')
    result = subprocess.run([tasklist, '/FI', 'IMAGENAME eq CityGameStudio64.exe', '/FO', 'CSV', '/NH'], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return b'CityGameStudio64.exe' in result.stdout

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--install', action='store_true')
    parser.add_argument('--uninstall', action='store_true')
    parser.add_argument('--game', type=Path)
    args = parser.parse_args()
    edition = 'offline'
    if (HOME / 'edition.txt').exists():
        edition = (HOME / 'edition.txt').read_text().strip()
    if args.install or args.uninstall:
        if game_running():
            raise ValueError('Сначала закройте City Game Studio.')
        print(uninstall(args.game or find_game()) if args.uninstall else install(args.game or find_game(), HOME / 'payload', edition))
        return
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox
    root = tk.Tk()
    root.title('CGS Polyglot — Install / Установка')
    root.geometry('850x410')
    root.resizable(False, False)
    box = ttk.Frame(root, padding=24)
    box.pack(fill='both', expand=True)
    ttk.Label(box, text='CGS Polyglot ' + VERSION, font=('Segoe UI', 23, 'bold')).pack(anchor='w')
    label = 'Offline · 17 languages · no keys / 17 языков без ключей' if edition == 'offline' else 'Online · MyMemory · no keys / без ключей'
    ttk.Label(box, text=label).pack(anchor='w', pady=(4, 18))
    ttk.Label(box, text='Close the game, choose its folder, then click Install.\nЗакройте игру, выберите её папку и нажмите Install / Установить.').pack(anchor='w', pady=(0, 18))
    path = tk.StringVar(value=str(find_game()))
    ttk.Label(box, text='City Game Studio folder / Папка игры').pack(anchor='w')
    row = ttk.Frame(box)
    row.pack(fill='x', pady=(5, 15))
    ttk.Entry(row, textvariable=path).pack(side='left', fill='x', expand=True)
    def browse():
        selected = filedialog.askdirectory(initialdir=path.get())
        if selected:
            path.set(selected)
    ttk.Button(row, text='Browse / Выбрать…', command=browse).pack(side='right', padx=(8, 0))
    def act(removing=False):
        try:
            if game_running():
                raise ValueError('Сначала закройте City Game Studio, затем повторите установку.')
            value = uninstall(Path(path.get())) if removing else install(Path(path.get()), HOME / 'payload', edition)
            messagebox.showinfo('CGS Polyglot', value)
        except Exception as exc:
            messagebox.showerror('CGS Polyglot', str(exc))
    buttons = ttk.Frame(box)
    buttons.pack(fill='x')
    ttk.Button(buttons, text='Install / Update — Установить', command=act).pack(side='left')
    ttk.Button(buttons, text='Uninstall / Удалить', command=lambda: act(True)).pack(side='right')
    ttk.Label(box, text='No keys or accounts required. Read README-EN.txt for help.\nКлючи и аккаунты не нужны. Справка: README-RU.txt.', wraplength=730).pack(anchor='w', pady=18)
    root.mainloop()

if __name__ == '__main__':
    main()
