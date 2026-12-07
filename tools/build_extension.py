"""Rebuild the Python binding with the same MSVC ABI as the CPU DLL."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
from prepare_ctranslate2 import prepare

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / 'tools' / 'CTranslate2'
sdk = ROOT / 'tools' / 'ct2-sdk'
shutil.copytree(source / 'include', sdk / 'include', dirs_exist_ok=True)
(sdk / 'lib').mkdir(exist_ok=True)
shutil.copy2(source / 'build-cpu' / 'Release' / 'ctranslate2.lib', sdk / 'lib' / 'ctranslate2.lib')
env = dict(os.environ, CTRANSLATE2_ROOT=str(sdk), CMAKE_BUILD_PARALLEL_LEVEL='4', CL='/utf-8')
subprocess.run([sys.executable, 'setup.py', 'build_ext', '--inplace'], cwd=source / 'python', env=env, check=True)
import sysconfig
dest = Path(sysconfig.get_paths()['platlib']) / 'ctranslate2'
extensions = list((source / 'python' / 'ctranslate2').glob('_ext*.pyd'))
if len(extensions) != 1:
    raise RuntimeError('Expected one rebuilt Python binding')
shutil.copy2(extensions[0], dest / extensions[0].name)
shutil.copy2(source / 'build-cpu' / 'Release' / 'ctranslate2.dll', dest / 'ctranslate2.dll')
for name in ('cudnn64_9.dll', 'libiomp5md.dll', 'vcomp140.dll'):
    p = dest / name
    if p.exists():
        if not dest.resolve().is_relative_to((ROOT / '.runtime-venv').resolve()):
            raise RuntimeError('Refusing to remove a file outside the runtime environment')
        p.unlink()
prepare()
print('CPU Python binding ready:', extensions[0].name)
