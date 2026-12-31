"""Build a byte-stable archive from a committed BoardProof public tree."""
import argparse
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import subprocess
import tarfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "PACKAGE-MANIFEST.txt"
TOPIC = "#嘉立创EDA AI生态热身赛".encode()
# Explicit public input families, including only the original fixture names.
PUBLIC = re.compile(
    r"(?:README\.md|index\.html|boardproof\.py|\.git(?:attributes|ignore)"
    r"|\.agents/skills/boardproof-review/(?:SKILL\.md|agents/openai\.yaml)"
    r"|(?:src|tools|tests)/[a-z0-9_]+\.(?:py|html|js)"
    r"|src/(?:before|after)\.png"
    r"|docs/(?:[a-z][a-z0-9-]*\.md|BoardProof\.(?:html|mp4)|guide\.html|(?:cover|walkthrough)\.jpg|(?:checklist|sensor)\.png|session\.cast)"
    r"|examples/(?:README\.md|generate\.py|schematic\.net|spare(?:-wired)?\.json|spare-nc\.csv|swap-intent\.json"
    r"|swap-plan\.csv|order-plan\.csv|order-[ab]\.epcb2|(?:base|swap|broken|rename|shift)/(?:[a-z]+\.eprj3|pcb/Main\.epcb2)))"
)
REQUIRED = {
    "README.md", "index.html", "boardproof.py", "tools/workbench.py", "tools/package_release.py",
    "docs/BoardProof.html", "docs/guide.html", "docs/BoardProof.mp4", "docs/demo.md", "docs/session.cast",
    "docs/cover.jpg", "docs/walkthrough.jpg", "docs/checklist.png", "docs/sensor.png",
    "src/before.png", "src/after.png",
    "tests/test_acceptance.py", "examples/generate.py", ".agents/skills/boardproof-review/SKILL.md"
}
PRIVATE_TEXT = re.compile(
    rb"(?:/(?:Users|home)/[^/\s]+/|[A-Za-z]:\\Users\\[^\\\s]+\\|"
    rb"(?<![A-Za-z0-9])1[3-9][0-9]{9}(?![A-Za-z0-9])|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    rb"(?:ghp_|github_pat_)[A-Za-z0-9_]{30,})"
)
MAX_TOTAL = 256 * 1024 * 1024


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def check_name(name):
    if not PUBLIC.fullmatch(name):
        raise ValueError(f"文件不在公开参赛范围内 {name!r}")


def check_public(files):
    missing = REQUIRED.difference(files)
    if missing:
        raise ValueError("缺少交付文件 " + ", ".join(sorted(missing)))
    for name, data in files.items():
        check_name(name)
        if name.endswith((".mp4", ".jpg", ".png")):
            continue
        if PRIVATE_TEXT.search(data):
            raise ValueError(f"请检查 {name} 中可能的本机路径、联系方式或密钥")
        data.decode("utf-8")
    for name in ("README.md", "docs/demo.md", "index.html"):
        if TOPIC not in files[name]:
            raise ValueError(f"{name} 缺少完整参赛话题")
    rows = files["docs/demo.md"].splitlines()
    for name in ("BoardProof.mp4", "session.cast"):
        value = digest(files[f"docs/{name}"])
        if f"| `{name}` | `{value}` |".encode() not in rows:
            raise ValueError(f"{name} 与演示说明中的 SHA-256 不符")


def public_tree(archive):
    files = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
        for item in source:
            if item.isdir():
                continue
            check_name(item.name)
            if not item.isfile() or item.name in files:
                raise ValueError(f"发现链接、特殊文件或重名条目 {item.name!r}")
            total += item.size
            if total > MAX_TOTAL:
                raise ValueError("交付文件总大小超过校验范围")
            files[item.name] = source.extractfile(item).read()
    check_public(files)
    return files


def file_list(commit, files):
    if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", commit):
        raise ValueError("无效 Git 提交号")
    lines = [f"# BoardProof {commit}"]
    for name in sorted(files):
        check_name(name)
        lines.append(f"{digest(files[name])}  {name}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def pack(commit, files):
    """No dependency on clock, file modes, OS or local zlib version."""
    check_public(files)
    entries = {**files, MANIFEST: file_list(commit, files)}
    if sum(map(len, entries.values())) > MAX_TOTAL:
        raise ValueError("交付文件与清单超出校验范围")
    prefix = f"BoardProof-{commit[:12]}/"
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as target:
        for name in sorted(entries):
            info = zipfile.ZipInfo(prefix+name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            target.writestr(info, entries[name])
    return stream.getvalue()


def write_new(path, data):
    if path.suffix.lower() != ".zip" or path.is_symlink():
        raise ValueError("输出应使用独立的 .zip 文件，不能是符号链接")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as out:
            out.write(data)
    except FileExistsError as exc:
        if not path.is_file() or path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError(f"拒绝覆盖已有内容 {path}，请另选输出路径") from exc


def parse_manifest(data):
    lines = data.decode("utf-8").splitlines()
    if not lines or not re.fullmatch(r"# BoardProof [a-f0-9]{40}(?:[a-f0-9]{24})?", lines[0]):
        raise ValueError("交付清单头格式错误")
    commit = lines[0].split()[-1]
    entries = {}
    for line in lines[1:]:
        if not re.fullmatch(r"[0-9a-f]{64}  .+", line):
            raise ValueError("文件校验行格式错误")
        value, name = line.split("  ", 1)
        check_name(name)
        if name in entries:
            raise ValueError("交付清单含重复文件")
        entries[name] = value
    return commit, entries


def verify_files(manifest, files):
    commit, expected = parse_manifest(manifest)
    if set(files) != set(expected):
        raise ValueError("交付清单与文件集合不符")
    for name, value in expected.items():
        if digest(files[name]) != value:
            raise ValueError(f"文件内容不符 {name}")
    check_public(files)
    if file_list(commit, files) != manifest:
        raise ValueError("交付清单顺序或换行格式不符")
    return commit, len(files)+1


def verify_zip(path):
    files = {}
    total = 0
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            prefix, separator, name = item.orig_filename.partition("/")
            if (not separator or not re.fullmatch(r"BoardProof-[0-9a-f]{12}", prefix)
                    or item.filename != item.orig_filename or name in files
                    or item.compress_type != zipfile.ZIP_STORED
                    or stat.S_IFMT(item.external_attr >> 16) != stat.S_IFREG):
                raise ValueError(f"非标准交付包条目 {item.orig_filename!r}")
            if name != MANIFEST:
                check_name(name)
            total += item.file_size
            if total > MAX_TOTAL:
                raise ValueError("交付包超出校验范围")
            files[name] = archive.read(item)
        commit, count = verify_files(files.pop(MANIFEST, b""), files)
        if any(not name.startswith(f"BoardProof-{commit[:12]}/") for name in archive.namelist()):
            raise ValueError("交付包目录与提交号不符")
        return commit, count


def verify_folder(root):
    """Check only shipped files. Reports generated after unpacking are ignored."""
    total = 0

    def read_file(name):
        nonlocal total
        path = root
        for part in name.split("/"):
            path /= part
            if path.is_symlink():
                raise ValueError(f"拒绝读取链接 {name}")
        if not path.is_file() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"缺少交付文件 {name}")
        total += path.stat().st_size
        if total > MAX_TOTAL:
            raise ValueError("交付包超出校验范围")
        return path.read_bytes()

    manifest = read_file(MANIFEST)
    _, names = parse_manifest(manifest)
    return verify_files(manifest, {name: read_file(name) for name in names})


def build(output):
    # "git archive" must never inherit a repository that happens to contain an
    # unpacked copy. Keep Git entirely out of the offline verification path.
    top = os.fsdecode(git("rev-parse", "--show-toplevel")).removesuffix("\n").removesuffix("\r")
    if not top or Path(top).resolve() != ROOT.resolve():
        raise ValueError("请在独立的 BoardProof Git 仓库中打包，不能使用上级仓库")
    if git("status", "--porcelain", "--untracked-files=normal").strip():
        raise ValueError("工作区有未提交文件，请先核实公开内容并提交")
    commit = git("rev-parse", "--verify", "HEAD").decode("ascii").strip()
    files = public_tree(git("archive", "--format=tar", commit))
    data = pack(commit, files)
    path = output or ROOT / "build" / f"BoardProof-{commit[:12]}.zip"
    write_new(path, data)
    return path


def main():
    parser = argparse.ArgumentParser(description="从当前 Git 提交生成 BoardProof 公开交付包，或离线核对已交付内容。")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--output", type=Path, help="指定新的 .zip 路径")
    group.add_argument("--verify", type=Path, metavar="PATH", help="校验交付 ZIP 或解压后的根目录，无需 Git")
    args = parser.parse_args()
    try:
        path = args.verify if args.verify is not None else build(args.output)
        if path.is_dir():
            commit, count = verify_folder(path)
        else:
            commit, count = verify_zip(path)
            print("SHA-256", digest(path.read_bytes()))
        print(f"PASS  {path}\n共 {count} 个文件，含校验清单\nGit {commit}")
    except (ValueError, OSError, RuntimeError, tarfile.TarError, zipfile.BadZipFile,
            subprocess.CalledProcessError) as exc:
        parser.error(f"打包或校验未完成。{exc}")


if __name__ == "__main__":
    main()
