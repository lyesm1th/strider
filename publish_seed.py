"""One-time publication of an exact code-only seed using the user's Git Credential Manager.
Never force-push, and never overwrite a repository that already contains application code.
"""
import argparse
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from launcher_engine import DEFAULT_REPO, DEFAULT_ROOT, allowed, copy_release, read_json

MARKER = 'STRIDER_BOOTSTRAP_ONLY_2026'


def git(args, cwd=None, timeout=300):
    env = os.environ.copy()
    # Initial publication is interactive: Git Credential Manager may open a browser.
    env.pop('GIT_TERMINAL_PROMPT', None)
    env.pop('GCM_INTERACTIVE', None)
    subprocess.run(['git', *args], cwd=cwd, env=env, check=True, timeout=timeout)


def publish(src, repo=DEFAULT_REPO, *, allow_local=False):
    if repo.rstrip('/').lower() != DEFAULT_REPO.lower() and not (allow_local and Path(repo).is_absolute()):
        raise ValueError('Публікація дозволена тільки в приватний репозиторій Strider')
    src = Path(src).resolve()
    if not (src / 'app.py').is_file():
        raise ValueError('Не знайдено повну початкову збірку')
    with tempfile.TemporaryDirectory(prefix='strider-publish-') as td:
        dst = Path(td) / 'repo'
        git(['clone', repo, str(dst)])
        entries = {p.name for p in dst.iterdir() if p.name != '.git'}
        if entries and not (entries <= {'STRIDER_BOOTSTRAP.md', '.gitignore'} and (dst / 'STRIDER_BOOTSTRAP.md').exists() and MARKER in (dst / 'STRIDER_BOOTSTRAP.md').read_text(encoding='utf-8')):
            if (dst / 'app.py').is_file() and (dst / 'version.json').is_file():
                print('Strider вже опубліковано. Наявні файли GitHub не змінено.')
                return 'already_published'
            raise RuntimeError('Репозиторій містить невідомі файли; публікацію зупинено')
        if not entries:
            git(['symbolic-ref', 'HEAD', 'refs/heads/main'], dst)
        (dst / 'STRIDER_BOOTSTRAP.md').unlink(missing_ok=True)
        for f in src.rglob('*'):
            rel = f.relative_to(src).as_posix()
            if f.is_file() and not f.is_symlink() and allowed(rel):
                target = dst / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, target)
        # The temporary repository contains allowlisted release files only.
        git(['add', '-A'], dst)
        git(['-c', 'user.name=Strider Release', '-c', 'user.email=strider-release@localhost', 'commit', '-m', 'Strider '+read_json(src/'version.json')['version']+': first complete code-only release'], dst)
        git(['push', 'origin', 'HEAD:refs/heads/main'], dst)
        print('Початкова версія опублікована в GitHub.')
        return 'published'


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    p.add_argument('--source',type=Path)
    p.add_argument('--wait',action='store_true')
    a=p.parse_args()
    current=read_json(a.root/'state'/'current.json',{})
    src=a.source or a.root/'app'/'versions'/current.get('release','')
    try:
        publish(src)
    except Exception as exc:
        print('Публікація не завершена:', type(exc).__name__)
        print('Локальне встановлення не втрачено. Перевірте Git for Windows і авторизацію GitHub.')
        if a.wait: input('Enter — закрити вікно')
        raise SystemExit(1)
    if a.wait: input('Enter — закрити вікно')
