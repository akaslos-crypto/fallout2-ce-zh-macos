#!/usr/bin/env python3
"""Build a personal, isolated macOS copy of Fallout 2 CE with offline Chinese."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

sys.dont_write_bytecode = True
import sources

ROOT = Path(__file__).resolve().parent
ENGINE = ROOT / 'engine'
DRAW = ROOT / 'renderer'
MIN_OS = '-mmacosx-version-min=12.0'
APP = 'Fallout2-ZH.app'
BINARY = 'Fallout2-ZH'
REQUIRED = ('master.dat', 'critter.dat', 'patch000.dat')


def run(*args, cwd=None, stdin=None):
    subprocess.run([str(x) for x in args], cwd=cwd, check=True, stdin=stdin)


def log(step, message):
    print(f'[{step}/6] {message}', flush=True)


def validate(game, output):
    if sys.platform != 'darwin' or sys.version_info < (3, 9):
        raise ValueError('需要 macOS 和 Python 3.9 或更新版本。')
    if not game.is_dir():
        raise ValueError('请选择原版游戏所在的文件夹。')
    for name in REQUIRED:
        if not (game / name).is_file() or (game / name).stat().st_size < 1024:
            raise ValueError(f'原版目录缺少有效的 {name}。')
    if os.path.lexists(output):
        raise ValueError('目标已存在，未覆盖任何文件。请指定新的文件夹名称。')
    if output.parent.resolve().is_relative_to(game) or output.parent.resolve().is_relative_to(ROOT):
        raise ValueError('请在游戏和安装工具的目录之外选择新位置。')


def write_media(baked):
    folder = baked / 'data'
    with (baked / 'media.bin').open('xb') as f:
        for file in sorted(folder.rglob('*')):
            if not file.is_file() or file.name.startswith('.'):
                continue
            name = file.relative_to(folder).as_posix().lower().encode('ascii')
            body = file.read_bytes()
            if len(name) >= 240 or len(body) >= 512*1024:
                raise ValueError(f'资源长度异常 {file.name}')
            f.write(struct.pack('<HI', len(name), len(body)) + name + body)


def compile_engine(tmp, src, contents, jobs):
    fw = contents / 'Frameworks'
    obj = tmp / 'objects'
    obj.mkdir()
    flags = ['-std=c++17', '-O2', MIN_OS, '-F', fw, '-I', fw / 'SDL2.framework/Headers',
             '-I', src, '-I', DRAW, '-Wno-deprecated-declarations', '-Wno-format-security',
             '-Wno-null-conversion', '-ffile-prefix-map=' + str(tmp) + '=.',
             '-ffile-prefix-map=' + str(ROOT) + '=.']
    units = [*sorted(src.glob('*.cc')), DRAW / 'raster.cpp']
    def compile_one(unit):
        dst = obj / (unit.stem + '.o')
        run('/usr/bin/clang++', *flags, '-c', unit, '-o', dst, cwd=tmp)
        return dst
    compiled = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for result in pool.map(compile_one, units):
            compiled.append(result)
            if len(compiled) % 30 == 0:
                print(f'编译进度  {len(compiled)}/{len(units)}', flush=True)
    run('/usr/bin/clang', MIN_OS, '-c', DRAW / 'embedded.s', '-o', obj / 'embed.o', cwd=tmp)
    run('/usr/bin/clang++', MIN_OS, *compiled, obj / 'embed.o', '-o', contents / 'MacOS' / BINARY,
        '-F', fw, '-Wl,-rpath,@executable_path/../Frameworks', '-framework', 'SDL2', '-lz', cwd=tmp)


def game_files(game, dest):
    # Strict allowlist. Never copy user configuration, loose scripts, save slots or maps.
    for folder in ['data/maps', 'data/SAVEGAME', 'data/art/tiles', 'data/proto/critters',
                   'data/proto/items', 'sound/music']:
        (dest / folder).mkdir(parents=True)
    for name in (*REQUIRED, 'f2_res.dat', 'data/art/tiles/grid000.FRM'):
        if (game / name).is_file():
            shutil.copyfile(game / name, dest / name)
    music = game / 'sound/music'
    if music.is_dir():
        for track in music.iterdir():
            if track.is_file() and not track.is_symlink() and track.suffix.lower() == '.acm':
                shutil.copyfile(track, dest / 'sound/music' / track.name)
    (dest / 'f2_res.ini').write_text(
        '[MAIN]\nSCR_WIDTH=800\nSCR_HEIGHT=500\nWINDOWED=0\n'
        '[IFACE]\nIFACE_BAR_MODE=0\nIFACE_BAR_WIDTH=800\nIFACE_BAR_SIDE_ART=1\nIFACE_BAR_SIDES_ORI=0\n')
    (dest / 'fallout2.cfg').write_text(
        '[system]\nmaster_dat=master.dat\nmaster_patches=data\ncritter_dat=critter.dat\n'
        'critter_patches=data\nlanguage=english\n[preferences]\nsubtitles=1\nlanguage_filter=0\n'
        '[sound]\nmusic_path1=sound\\music\\\nmusic_path2=sound\\music\\\n')


def build(args):
    game = args.game.expanduser().resolve()
    output = args.output.expanduser().absolute()
    local = args.sources.expanduser().resolve()
    log(1, '检查游戏目录和安装位置')
    validate(game, output)
    output.parent.mkdir(exist_ok=True, parents=True)
    if shutil.disk_usage(output.parent).free < 1024**3:
        raise ValueError('目标磁盘需要至少 1 GB 可用空间。')
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.f2zh-') as tmpdir:
        tmp = Path(tmpdir)
        dest = tmp / 'product'
        app = dest / APP
        contents = app / 'Contents'
        res = contents / 'Resources'
        fw = contents / 'Frameworks'
        for d in (res, fw, contents / 'MacOS'):
            d.mkdir(parents=True)
        log(2, '核对 CE 1.2.0、中文资源与 SDL2')
        ce, zh, dmg = [sources.obtain(n, local, tmp, args.offline)
                       for n in (sources.CE, sources.ZH, sources.SDL)]
        source = tmp / 'ce'
        sources.zip_digest(ce, source)
        with (ENGINE / 'ce-1.2.0.patch').open('rb') as patch:
            run('/usr/bin/patch', '-s', '-p1', '-F', '0', cwd=source, stdin=patch)
        with sources.sdl_volume(dmg, tmp, local) as volume:
            shutil.copytree(volume / 'SDL2.framework', fw / 'SDL2.framework', symlinks=True)
            shutil.copyfile(volume / 'License.txt', res / 'SDL2-license.txt')
        for name in ('LICENSE.md', 'Modified.txt'):
            shutil.copyfile(ENGINE / name, res / name)
        shutil.copyfile(source / 'os/macos/fallout2-ce.icns', res / 'fallout2-ce.icns')
        shutil.copyfile(ENGINE / 'Info.plist', contents / 'Info.plist')

        log(3, '对齐消息编号、转换简体中文、生成界面和字幕')
        baked = tmp / 'baked'
        run(sys.executable, '-B', ROOT / 'text/build.py', '--game', game, '--translation', zh,
            '--out', baked)
        run(sys.executable, '-B', ROOT / 'art/build.py', '--game', game, '--pack', zh,
            '--out', baked / 'data/art/intrface')
        write_media(baked)
        log(4, '在这台 Mac 上生成十种字号的点阵字库')
        run('/usr/bin/clang++', '-std=c++17', MIN_OS, '-O2', DRAW / 'build_atlas.cc',
            '-framework', 'CoreFoundation', '-framework', 'CoreText', '-framework', 'CoreGraphics',
            '-lz', '-o', tmp / 'atlas')
        run(tmp / 'atlas', cwd=tmp)
        log(5, '编译并签名本地中文应用')
        compile_engine(tmp, source / 'src', contents, args.jobs)
        run('/usr/bin/codesign', '--force', '--sign', '-', '--timestamp=none', fw / 'SDL2.framework')
        run('/usr/bin/codesign', '--force', '--sign', '-', '--timestamp=none', app)
        run('/usr/bin/codesign', '--verify', '--deep', '--strict', app)
        log(6, '复制原版数据、创建独立存档目录')
        game_files(game, dest)
        if os.path.lexists(output):
            raise ValueError('安装期间目标目录已被创建，已停止以避免覆盖。')
        dest.rename(output)
    print(f'安装完成。打开 {output / APP}', flush=True)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--game', type=Path, required=True, help='English Fallout 2 folder')
    ap.add_argument('--output', type=Path, required=True, help='A new directory, outside the original game and this repo')
    ap.add_argument('--sources', type=Path, default=ROOT / 'sources')
    ap.add_argument('--offline', action='store_true', help='Never fetch missing dependencies')
    ap.add_argument('--jobs', type=int, default=min(os.cpu_count() or 2, 6), choices=range(1, 17))
    try:
        build(ap.parse_args())
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, zipfile.BadZipFile) as err:
        sys.exit(f'安装未完成。{err}')
