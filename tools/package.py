"""Build a self-contained skill archive without local state or bytecode."""
import hashlib
from pathlib import Path
import re
import zipfile

root = Path(__file__).resolve().parents[1]
skill = root / 'skills/codex-disk-insight'
scripts = skill / 'scripts'
version = (skill / 'VERSION').read_text('ascii').strip()
if not re.fullmatch(r'[0-9]+[.][0-9]+[.][0-9]+', version):
    raise ValueError('Invalid VERSION')
for name in ('README.md', 'README.en.md'):
    if not (root / name).read_text('utf8').splitlines()[0].endswith(' ' + version):
        raise ValueError('Version mismatch in ' + name)
startup = (scripts / 'start.cmd').read_text('ascii')
for name in ('embed', 'wheel'):
    package = scripts / 'packages' / (name + '.zip')
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    if f'call :install {name} {digest} ' not in startup:
        raise ValueError('Runtime checksum mismatch for ' + name)
files = [skill / name for name in ('VERSION', 'SKILL.md', 'THIRD_PARTY.md', 'agents/openai.yaml')]
files.extend(scripts.glob('*.py'))
files.extend(scripts / name for name in (
    'dashboard.js', 'project_dashboard.html', 'studio.css', 'start.cmd', 'requirements.txt',
    'lucide-icons.json', 'lucide-LICENSE', 'packages/embed.zip', 'packages/wheel.zip',
    'vendor/echarts.min.js', 'vendor/echarts-LICENSE', 'vendor/echarts-NOTICE'))
out = root / 'dist'
out.mkdir(exist_ok=True)
archive = out / f'{skill.name}-{version}-windows-x64.zip'
with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED) as bundle:
    for path in sorted(files):
        info = zipfile.ZipInfo(path.relative_to(skill.parent).as_posix())
        bundle.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
with zipfile.ZipFile(archive) as bundle:
    if bundle.testzip() is not None:
        raise ValueError('Archive validation failed')
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n', encoding='ascii')
print(archive, digest)
