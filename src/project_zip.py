"""Read the selected files from one zipped EasyEDA Pro folder project."""
from contextlib import contextmanager
from pathlib import PurePosixPath
import stat
import unicodedata
import zipfile
import zlib


MAX_ARCHIVE = 512 * 1024 * 1024
MAX_ENTRIES = 10_000
MAX_INDEX = 8 * 1024 * 1024
MAX_PCB = 256 * 1024 * 1024


def _files(archive):
    entries = archive.infolist()
    if len(entries) > MAX_ENTRIES:
        raise ValueError(f"ZIP 条目数超过 {MAX_ENTRIES}")
    files, seen = {}, set()
    for item in entries:
        raw = item.orig_filename
        name = unicodedata.normalize("NFC", raw.removesuffix("/"))
        parts = name.split("/")
        if (raw != item.filename or "\x00" in raw or "\\" in raw or ":" in parts[0]
                or any(p in ("", ".", "..") for p in parts)):
            raise ValueError(f"ZIP 路径无效 {raw!r}")
        kind = stat.S_IFMT(item.external_attr >> 16)
        if kind and kind != (stat.S_IFDIR if item.is_dir() else stat.S_IFREG):
            raise ValueError(f"ZIP 含链接或特殊条目 {raw!r}")
        if "__MACOSX" in parts or parts[-1].startswith("._"):
            continue
        key = name.casefold()
        if key in seen:
            raise ValueError(f"ZIP 路径重复 {raw!r}")
        seen.add(key)
        if not item.is_dir():
            files[name] = item
    return files


def _member(archive, item, limit):
    if item.flag_bits & 1:
        raise ValueError(f"ZIP 文件已加密 {item.filename!r}")
    if item.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ValueError(f"ZIP 仅支持存储或 Deflate 压缩 {item.filename!r}")
    if item.file_size > limit:
        raise ValueError(f"ZIP 文件解压后超过 {limit} 字节 {item.filename!r}")
    return zipfile.Path(archive, item.filename)


@contextmanager
def open_project_zip(path):
    """Yield the index and a board lookup. Neither is extracted to disk."""
    if path.stat().st_size > MAX_ARCHIVE:
        raise ValueError(f"ZIP 大小超过 {MAX_ARCHIVE} 字节")
    try:
        with zipfile.ZipFile(path) as archive:
            files = _files(archive)
            indices = [PurePosixPath(n) for n in files if n.lower().endswith(".eprj3")]
            if len(indices) != 1:
                raise ValueError("ZIP 中须有且仅有一个 .eprj3 索引，请每个版本单独打包")
            index = indices[0]

            def board(title):
                filename = index.parent / "pcb" / (unicodedata.normalize("NFC", title) + ".epcb2")
                if str(filename) not in files:
                    raise ValueError(f"ZIP 中缺少 {filename}，请保留工程目录结构")
                return _member(archive, files[str(filename)], MAX_PCB)

            yield _member(archive, files[str(index)], MAX_INDEX), board
    except (zipfile.BadZipFile, EOFError, zlib.error, NotImplementedError, RuntimeError) as error:
        raise ValueError(f"ZIP 损坏或格式不受支持，{error}") from error
