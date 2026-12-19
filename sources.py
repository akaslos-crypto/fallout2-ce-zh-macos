"""Retrieve or import exact public dependencies. Nothing from the game is sent."""
from contextlib import contextmanager
from pathlib import Path, PurePosixPath
import hashlib
import os
import subprocess
from zipfile import ZipFile

CE = 'fallout2-ce-1.2.0.zip'
ZH = 'FO2_UPU_TChinese-870bcaa.zip'
SDL = 'SDL2-2.30.11.dmg'
URL = {
    CE: 'https://github.com/alexbatalov/fallout2-ce/archive/refs/tags/v1.2.0.zip',
    ZH: 'https://github.com/NovaRain/FO2_UPU_TChinese/archive/870bcaa58c0d6a4ad46a0dd2da57540425e60ad2.zip',
    SDL: 'https://github.com/libsdl-org/SDL/releases/download/release-2.30.11/SDL2-2.30.11.dmg',
}
# ZIP identity is a digest of sorted member names and their SHA-256 digests,
# excluding the archive's top-level folder. No dependence on compression or time.
EXPECTED = {
    CE: '3714ef72dadb9f9360fea219aac6d1940eb4735b1932947701572078f4aabf9d',
    ZH: '84510bd2cb43f708b0d1700c5e0d4170a49060a4c943534d8cbb36665ce454f5',
    SDL: '7b9daa7b8440e5a15f1a596df5a1ba326e3f6bf805a0307ce68ba2876192235f',
}


def zip_digest(path, extract=None):
    digest = hashlib.sha256()
    dirs = set()
    names = set()
    budget = 64 * 1024 * 1024
    with ZipFile(path) as z:
        for f in sorted(z.infolist(), key=lambda entry: entry.filename):
            if f.is_dir():
                continue
            parts = f.filename.split('/')
            budget -= f.file_size
            if (budget < 0 or len(parts) < 2 or '\\' in f.filename
                    or any(k in ('', '.', '..') for k in parts)):
                raise ValueError('ZIP 目录或大小异常。')
            dirs.add(parts[0])
            name = '/'.join(parts[1:])
            if len(dirs) > 1 or name in names:
                raise ValueError('ZIP 根目录或文件重复。')
            names.add(name)
            body = z.read(f)
            digest.update(name.encode() + b'\0' + hashlib.sha256(body).digest())
            if extract:
                target = extract / PurePosixPath(name)
                target.parent.mkdir(exist_ok=True, parents=True)
                with target.open('xb') as dst:
                    dst.write(body)
    return digest.hexdigest()


def obtain(name, local, tmp, offline):
    path = local / name
    if name == CE and not path.exists() and (local / 'v1.2.0.zip').is_file():
        path = local / 'v1.2.0.zip'
    if name == ZH and not path.exists():
        for other in ('FO2_UPU_TChinese-master.zip', URL[ZH].split('/')[-1],
                      'FO2_UPU_TChinese-' + URL[ZH].split('/')[-1]):
            if (local / other).is_file():
                path = local / other
                break
    dst = tmp / name
    if path.is_file():
        if path.stat().st_size > 32*1024*1024:
            raise ValueError(f'{name} 超出预期大小。')
        dst.write_bytes(path.read_bytes())
    elif offline:
        raise ValueError(f'离线模式缺少 {name}。请检查 {local}。')
    else:
        print('下载 ' + name, flush=True)
        subprocess.run(['/usr/bin/curl', '-q', '-fsSL', '--proto', '=https',
                        '--proto-redir', '=https', '--retry', '2', '--connect-timeout', '15',
                        '--max-time', '180', '--max-filesize', '33554432',
                        '-o', str(dst), URL[name]], check=True)
    digest = hashlib.sha256(dst.read_bytes()).hexdigest() if name == SDL else zip_digest(dst)
    if digest != EXPECTED[name]:
        raise ValueError(f'{name} 与已测试版本不同。请按 README 获取指定版本。')
    print('已核对 ' + name, flush=True)
    return dst


def verified_volume(volume):
    base = volume / 'SDL2.framework'
    notice = volume / 'License.txt'
    if (not notice.is_file() or notice.is_symlink() or notice.stat().st_size > 4096
            or hashlib.sha256(notice.read_bytes()).hexdigest()
            != '37b975b5273734ea157fb1e363d06191036f289eca7767f736967816bedd156f'):
        return False
    if not base.is_dir() or base.is_symlink():
        return False
    digest = hashlib.sha256()
    for f in sorted(base.rglob('*')):
        if f.is_symlink():
            value = b'L' + os.readlink(f).encode()
        elif f.is_file():
            value = b'F' + hashlib.sha256(f.read_bytes()).digest()
        else:
            continue
        digest.update(f.relative_to(base).as_posix().encode() + b'\0' + value)
    return digest.hexdigest() == '48dc800e2092d7e1f8ad02bd77e72bb28b64ed97169150aec59a23556730d077'


@contextmanager
def sdl_volume(dmg, tmp, local=None):
    if local is not None and (local / 'SDL2').exists():
        expanded = local / 'SDL2'
        if expanded.is_symlink() or not verified_volume(expanded):
            raise ValueError('手动复制的 SDL2 未通过校验。请重新从指定的 DMG 复制，或移走 sources/SDL2 文件夹。')
        yield expanded
        return
    current = Path('/Volumes/SDL2')
    if verified_volume(current):
        yield current
        return
    mount = tmp / 'sdl'
    try:
        subprocess.run(['/usr/bin/hdiutil', 'attach', '-nobrowse', '-readonly',
                        '-mountpoint', str(mount), str(dmg)], check=True)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError('无法自动挂载 SDL2。请按 docs/BUILD.md 下载并打开指定的 SDL2 磁盘映像，再试一次。') from exc
    try:
        if not verified_volume(mount):
            raise ValueError('SDL2.framework 校验失败。')
        yield mount
    finally:
        subprocess.run(['/usr/bin/hdiutil', 'detach', str(mount)], check=True)
