"""Build-environment compatibility fix for CTranslate2 4.6 on Windows.

Replace its legacy pkg_resources DLL-directory lookup with the standard
library equivalent, so current setuptools can be used. Native code is unchanged.
Run explicitly after installing requirements, inside a virtual environment.
"""
import importlib.metadata
import importlib.util
from pathlib import Path
import sys


OLD = '''    import pkg_resources

    module_name = sys.modules[__name__].__name__
    package_dir = pkg_resources.resource_filename(module_name, "")'''
NEW = '    package_dir = os.path.dirname(os.path.abspath(__file__))'


def prepare():
    if sys.prefix == sys.base_prefix:
        raise RuntimeError('Run this build step inside a virtual environment')
    if importlib.metadata.version('ctranslate2') != '4.6.0':
        raise RuntimeError('This compatibility patch is only for CTranslate2 4.6.0')
    spec = importlib.util.find_spec('ctranslate2')
    if spec is None or spec.origin is None:
        raise RuntimeError('Install CTranslate2 first')
    path = Path(spec.origin).resolve()
    if not path.is_relative_to(Path(sys.prefix).resolve()):
        raise RuntimeError('Refusing to modify a package outside this virtual environment')
    text = path.read_text(encoding='utf-8')
    if OLD in text:
        path.write_text(text.replace(OLD, NEW, 1), encoding='utf-8')
    elif NEW not in text or 'import pkg_resources' in text:
        raise RuntimeError('Unexpected CTranslate2 initializer; review the upstream change')
    print('CTranslate2 DLL lookup uses __file__; no pkg_resources dependency')


if __name__ == '__main__':
    prepare()
