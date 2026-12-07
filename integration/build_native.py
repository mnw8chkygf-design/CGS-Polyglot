"""Package separate online/offline native mod editions and their sources."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'build-native'
RELEASE = ROOT / 'release-native'

def run(args):
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', *args], cwd=ROOT, check=True)

def pack(folder, path):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for p in sorted(folder.rglob('*')):
            if p.is_file():
                z.write(p, folder.name + '/' + str(p.relative_to(folder)))
    print(path.name, path.stat().st_size, hashlib.sha256(path.read_bytes()).hexdigest(), flush=True)

def main():
    RELEASE.mkdir(exist_ok=True)
    WORK.mkdir(exist_ok=True)
    run(['--onefile', '--windowed', '--name', 'CGS-Polyglot-Setup', '--distpath', str(WORK / 'setup'),
         '--workpath', str(WORK / 'setup-work'), '--specpath', str(WORK), str(ROOT / 'integration/installer.py')])
    for edition in ('offline', 'online'):
        dist = WORK / edition
        args = ['--onedir', '--windowed', '--name', 'CGS-Polyglot-Worker', '--distpath', str(dist),
                '--workpath', str(WORK / (edition + '-work')), '--specpath', str(WORK), '--paths', str(ROOT),
                '--exclude-module', 'tkinter', '--exclude-module', 'transformers', '--exclude-module', 'torch',
                '--exclude-module', 'huggingface_hub', '--exclude-module', 'scipy', '--exclude-module', 'pytest']
        if edition == 'offline':
            args += ['--collect-all', 'ctranslate2', '--collect-all', 'sentencepiece']
        else:
            args += ['--exclude-module', 'ctranslate2', '--exclude-module', 'sentencepiece', '--exclude-module', 'numpy']
        run(args + [str(ROOT / 'integration/worker.py')])
        stage = RELEASE / ('CGS-Polyglot-' + edition.capitalize() + '-0.3.1')
        payload = stage / 'payload/Polyglot'
        payload.mkdir(parents=True, exist_ok=True)
        shutil.copytree(dist / 'CGS-Polyglot-Worker', payload, dirs_exist_ok=True)
        shutil.copy2(WORK / 'setup/CGS-Polyglot-Setup.exe', stage / 'CGS-Polyglot-Setup.exe')
        shutil.copy2(ROOT / 'integration/cgs_polyglot.gd', payload / 'cgs_polyglot.gd')
        shutil.copy2(ROOT / 'glossary_en_ru.json', payload / 'glossary_en_ru.json')
        shutil.copy2(ROOT / 'integration/terminology.json', payload / 'terminology.json')
        shutil.copy2(ROOT / 'integration/ui_locales.json', payload / 'ui_locales.json')
        shutil.copy2(ROOT / 'integration/UI-LOCALE-NOTICE.txt', payload / 'UI-LOCALE-NOTICE.txt')
        (stage / 'edition.txt').write_text(edition + '\n', encoding='utf-8')
        (payload / 'edition.txt').write_text(edition + '\n', encoding='utf-8')
        if edition == 'offline':
            shutil.copytree(ROOT / 'models/opus-mt-en-ru-int8', payload / 'models/opus-mt-en-ru-int8', dirs_exist_ok=True)
            shutil.copytree(ROOT / 'models/m2m100-int8', payload / 'models/m2m100-int8', dirs_exist_ok=True)
        else:
            if (payload / 'models').exists():
                raise RuntimeError('Online edition must not contain a model')
        shutil.copy2(ROOT / 'LICENSE.txt', stage / 'LICENSE.txt')
        shutil.copy2(ROOT / 'integration/README-RU.txt', stage / 'README-RU.txt')
        shutil.copy2(ROOT / 'integration/README-EN.txt', stage / 'README-EN.txt')
        for doc in ('README-RU.txt', 'README-EN.txt'):
            shutil.copy2(stage / doc, payload / doc)
        shutil.copy2(ROOT / 'LICENSE.txt', payload / 'LICENSE.txt')
        # Preserve all notices even in the smaller edition; this also covers
        # the separate installer's Python/Tcl/Tk bootloader dependencies.
        shutil.copytree(ROOT / 'dist/CGS-Polyglot/licenses', stage / 'licenses', dirs_exist_ok=True)
        notes = (ROOT / 'THIRD-PARTY-NOTICES.txt').read_text(encoding='utf-8')
        notes = notes.replace('CGS Polyglot 0.1.0', 'CGS Polyglot native 0.3.1')
        notes += '\nNative edition: the in-game script uses the Godot runtime and fonts from the installed game. No game runtime/font assets are redistributed.\n'
        notes += 'Multilingual offline model: facebook/m2m100_418M (MIT), pinned revision 55c2e61bbf05dfb8d7abccdc3fae6fc8512fd636. Converted to CTranslate2 INT8; model card, license and provenance are inside models/m2m100-int8.\n'
        notes += 'Online mode uses the anonymous MyMemory/Translated API, subject to its Terms of Service and published limits. No service credentials are bundled.\nhttps://mymemory.translated.net/terms-and-conditions\n'
        (stage / 'THIRD-PARTY-NOTICES.txt').write_text(notes, encoding='utf-8')
        inventory = {str(p.relative_to(stage)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in sorted(stage.rglob('*')) if p.is_file() and p.name != 'SHA256SUMS.json'}
        (stage / 'SHA256SUMS.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
        pack(stage, RELEASE / (stage.name + '.zip'))
    source = RELEASE / 'CGS-Polyglot-Native-Sources-0.3.1'
    source.mkdir(exist_ok=True)
    for name in ('polyglot.py', 'test_polyglot.py', 'glossary_en_ru.json', 'LICENSE.txt', 'requirements.txt', 'requirements-build.txt', 'THIRD-PARTY-NOTICES.txt', '.gitignore', 'README-RU.txt', 'WORKSHOP-RU.txt'):
        shutil.copy2(ROOT / name, source / name)
    for name in ('cgs_polyglot.gd', 'worker.py', 'installer.py', 'build_native.py', 'test_native.py', 'languages.py', 'multilingual.py', 'reviewed_terms_ru.json', 'terminology.json', 'ui_locales.json', 'UI-LOCALE-NOTICE.txt', 'README-RU.txt', 'README-EN.txt'):
        p = source / 'integration' / name
        p.parent.mkdir(exist_ok=True)
        shutil.copy2(ROOT / 'integration' / name, p)
    (source / 'tools').mkdir(exist_ok=True)
    for name in ('prepare_model.py', 'prepare_ctranslate2.py', 'model_converter.py', 'build_cpu.ps1', 'build_extension.py', 'build_release.py', 'offline_check.py', 'prepare_multilingual.py'):
        shutil.copy2(ROOT / 'tools' / name, source / 'tools' / name)
    shutil.copy2(ROOT / 'BUILDING.txt', source / 'BUILDING.txt')
    (source / 'BUILDING-NATIVE.txt').write_text('Build the OPUS model and CPU binding using BUILDING.txt. In the build-only .venv also run tools/prepare_multilingual.py to fetch/verify/convert pinned M2M100 weights. Then run:\n.runtime-venv/Scripts/python.exe integration/build_native.py\nThe builder uses licenses from dist/CGS-Polyglot/licenses (created by tools/build_release.py).\nTests: python -m unittest -v test_polyglot integration.test_native\n', encoding='utf-8')
    # Publication drafts, email correspondence and artwork are not source-code
    # dependencies. Keep the source archive restricted to this explicit list.
    pack(source, RELEASE / (source.name + '.zip'))

if __name__ == '__main__':
    main()
