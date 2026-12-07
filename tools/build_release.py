"""Build a public portable ZIP without any third-party mod content."""
import argparse
import hashlib
import importlib.metadata
import json
import pathlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / 'dist' / 'CGS-Polyglot'
REL = ROOT / 'release'
CT2 = ROOT / 'tools' / 'CTranslate2'
DOCS = ['README-RU.txt', 'LICENSE.txt', 'WORKSHOP-RU.txt', 'glossary_en_ru.json']
SOURCES = ['polyglot.py', 'test_polyglot.py', 'requirements.txt', 'requirements-build.txt', '.gitignore'] + DOCS


def download_license(url, name):
    p = APP / 'licenses' / name
    if not p.exists():
        urllib.request.urlretrieve(url, p)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--skip-build', action='store_true')
    args = parser.parse_args()
    if not args.skip_build:
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--windowed',
                        '--name', 'CGS-Polyglot', '--collect-all', 'ctranslate2', '--collect-all', 'sentencepiece',
                        '--exclude-module', 'transformers', '--exclude-module', 'torch', '--exclude-module', 'huggingface_hub',
                        '--exclude-module', 'scipy', '--exclude-module', 'pytest', str(ROOT / 'polyglot.py')], cwd=ROOT, check=True)
    native = CT2 / 'build-cpu' / 'Release' / 'ctranslate2.dll'
    if not native.is_file():
        raise RuntimeError('Build the CPU-only DLL using tools/build_cpu.ps1 first')
    native_dest = APP / '_internal' / 'ctranslate2'
    shutil.copy2(native, native_dest / 'ctranslate2.dll')
    import pefile
    imports = [e.dll.decode().lower() for e in pefile.PE(str(native)).DIRECTORY_ENTRY_IMPORT]
    if any(any(x in dll for x in ('cudnn', 'libiomp', 'vcomp', 'mkl')) for dll in imports):
        raise RuntimeError('CPU DLL still imports CUDA/MKL/OpenMP; finish the CPU build first')
    # The CPU build has no imports of cuDNN or OpenMP. Remove these
    # wheel-only files from the freshly built package, never from the user's PC.
    for name in ('cudnn64_9.dll', 'libiomp5md.dll', 'vcomp140.dll'):
        for p in (APP / '_internal').rglob(name):
            if not p.resolve().is_relative_to(APP.resolve()):
                raise RuntimeError('Refusing to remove a file outside the build output')
            p.unlink()
    model = ROOT / 'models' / 'opus-mt-en-ru-int8'
    shutil.copytree(model, APP / 'models' / model.name, dirs_exist_ok=True)
    for name in DOCS:
        shutil.copy2(ROOT / name, APP / name)
    licenses = APP / 'licenses'
    licenses.mkdir(exist_ok=True)
    for package in ['numpy', 'PyYAML', 'setuptools', 'pyinstaller']:
        dist = importlib.metadata.distribution(package)
        for f in dist.files or []:
            if any(word in str(f).lower() for word in ('license', 'copying', 'notice')):
                p = pathlib.Path(dist.locate_file(f))
                if p.is_file():
                    dest = licenses / package / pathlib.Path(str(f))
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dest)
    shutil.copy2(pathlib.Path(sys.base_prefix) / 'LICENSE.txt', licenses / 'Python-3.11-LICENSE.txt')
    local_licenses = {'CTranslate2-MIT.txt': 'LICENSE', 'ruy-Apache-2.0.txt': 'third_party/ruy/LICENSE',
                      'cpu_features-Apache-2.0.txt': 'third_party/cpu_features/LICENSE',
                      'cpuinfo-BSD.txt': 'third_party/ruy/third_party/cpuinfo/LICENSE',
                      'clog-BSD.txt': 'third_party/ruy/third_party/cpuinfo/deps/clog/LICENSE',
                      'spdlog-MIT.txt': 'third_party/spdlog/LICENSE'}
    for dest, src in local_licenses.items():
        shutil.copy2(CT2 / src, licenses / dest)
    # Keep the copyright/license notices embedded in these unmodified headers.
    for name in ('BS_thread_pool_light.hpp', 'avx_mathfun.h', 'avx512_mathfun.h', 'neon_mathfun.h'):
        shutil.copy2(CT2 / 'third_party' / name, licenses / name)
    urls = {
        'SentencePiece-Apache-2.0.txt': 'https://raw.githubusercontent.com/google/sentencepiece/v0.2.1/LICENSE',
        'SentencePiece-absl-LICENSE.txt': 'https://raw.githubusercontent.com/google/sentencepiece/v0.2.1/third_party/absl/LICENSE',
        'SentencePiece-darts-LICENSE.txt': 'https://raw.githubusercontent.com/google/sentencepiece/v0.2.1/third_party/darts_clone/LICENSE',
        'SentencePiece-esaxx-LICENSE.txt': 'https://raw.githubusercontent.com/google/sentencepiece/v0.2.1/third_party/esaxx/LICENSE',
        'SentencePiece-protobuf-LICENSE.txt': 'https://raw.githubusercontent.com/google/sentencepiece/v0.2.1/third_party/protobuf-lite/LICENSE',
        'BS-thread-pool-MIT.txt': 'https://raw.githubusercontent.com/bshoshany/thread-pool/v3.5.0/LICENSE.txt',
        'SIMD-Utils-BSD-2.txt': 'https://raw.githubusercontent.com/JishinMaster/simd_utils/master/LICENSE',
        'pybind11-BSD-3.txt': 'https://raw.githubusercontent.com/pybind/pybind11/v2.13.6/LICENSE',
        'Tcl-license.terms': 'https://raw.githubusercontent.com/tcltk/tcl/core-8-6-12/license.terms',
        'Tk-license.terms': 'https://raw.githubusercontent.com/tcltk/tk/core-8-6-12/license.terms',
        'OpenSSL-1.1.1-LICENSE.txt': 'https://raw.githubusercontent.com/openssl/openssl/OpenSSL_1_1_1q/LICENSE',
        'nlohmann-json-MIT.txt': 'https://raw.githubusercontent.com/nlohmann/json/v3.11.2/LICENSE.MIT',
    }
    for name, url in urls.items():
        download_license(url, name)
    notices = '''CGS Polyglot 0.1.0 — third-party software notices

CGS Polyglot original code and gaming terminology glossary: MIT (LICENSE.txt).
No third-party game mods, logos or their pre-existing translations are bundled.

Helsinki-NLP/opus-mt-en-ru: Language Technology Research Group,
University of Helsinki; model card states Apache-2.0 at revision
bb09c99d180016eac6819df3dae68edb1690fdee.
https://huggingface.co/Helsinki-NLP/opus-mt-en-ru/tree/bb09c99d180016eac6819df3dae68edb1690fdee
Changes: conversion to CTranslate2 format, INT8 quantization.
Full model card, license and hashes: models/opus-mt-en-ru-int8/.

CTranslate2 4.6.0: OpenNMT contributors, MIT.
https://github.com/OpenNMT/CTranslate2/tree/617405f4b050e994e829d527da6caa0e0030afe7
Native DLL rebuilt from unchanged upstream sources with Ruy CPU backend;
WITH_CUDA=OFF, WITH_CUDNN=OFF, WITH_MKL=OFF, OPENMP_RUNTIME=NONE.
The unmodified upstream Python extension sources are rebuilt with the same
MSVC toolchain (pybind11 2.13.6, BSD-3-Clause). No CUDA/cuDNN/Intel OpenMP
runtime DLL is included. CPU build details: tools/build_cpu.ps1 in sources.
Embedded dependencies: Ruy (Apache-2.0), cpu_features (Apache-2.0),
cpuinfo/clog (BSD), spdlog/fmt (MIT), nlohmann/json (MIT),
BS thread pool (MIT) and SIMD math headers (MIT/zlib/BSD).
https://github.com/bshoshany/thread-pool
Full third-party licenses and unmodified header notices are in licenses/.

SentencePiece 0.2.1: Google Inc., Apache-2.0; license in licenses/.
NumPy 2.4.6: NumPy Developers; BSD and embedded component licenses,
including OpenBLAS, are preserved in licenses/numpy/.
PyYAML 6.0.4: MIT. setuptools 84.2.1: MIT with bundled notices.
Python 3.11: PSF and bundled software licenses; Python LICENSE is included.
Tcl/Tk: permissive licenses; complete terms included.
OpenSSL 1.1.1: OpenSSL/SSLeay licenses; complete terms included.
PyInstaller 6.22.3: GPL with bootloader exception; full terms included.
https://pyinstaller.org/en/stable/license.html
Microsoft Visual C++/UCRT runtime binaries are redistributable
components of the installed Visual Studio Build Tools toolchain.
https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files
https://visualstudio.microsoft.com/license-terms/vs2022-ga-diagnosticbuildtools/
These components remain subject to their respective Microsoft license terms.

The MIT license of CGS Polyglot does not relicense these components or
any user-supplied mod content. No affiliation or endorsement is implied.

CTranslate2 Windows Python initializer: the build step replaces the legacy
pkg_resources DLL-directory lookup with os.path.dirname(os.path.abspath(__file__)).
This compatibility change permits current setuptools; native inference code is
unchanged. See tools/prepare_ctranslate2.py.
'''
    (APP / 'THIRD-PARTY-NOTICES.txt').write_text(notices, encoding='utf-8')
    (ROOT / 'THIRD-PARTY-NOTICES.txt').write_text(notices, encoding='utf-8')
    source_dir = APP / 'source'
    source_dir.mkdir(exist_ok=True)
    for name in SOURCES + ['THIRD-PARTY-NOTICES.txt', 'BUILDING.txt']:
        shutil.copy2(ROOT / name, source_dir / name)
    for p in (ROOT / 'tools').glob('*.py'):
        dest = source_dir / 'tools' / p.name
        dest.parent.mkdir(exist_ok=True)
        shutil.copy2(p, dest)
    shutil.copy2(ROOT / 'tools' / 'build_cpu.ps1', source_dir / 'tools' / 'build_cpu.ps1')
    # Per-file release manifest excludes itself to avoid circular hashing.
    manifest = {str(p.relative_to(APP)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(APP.rglob('*')) if p.is_file() and p.name != 'SHA256SUMS.json'}
    (APP / 'SHA256SUMS.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    REL.mkdir(exist_ok=True)
    for suffix, base in [('portable', APP), ('sources', source_dir)]:
        zip_path = REL / f'CGS-Polyglot-{suffix}-0.1.0.zip'
        with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for p in sorted(base.rglob('*')):
                if p.is_file():
                    z.write(p, base.name + '/' + str(p.relative_to(base)))
        print(zip_path.name, zip_path.stat().st_size, hashlib.sha256(zip_path.read_bytes()).hexdigest())


if __name__ == '__main__':
    main()
