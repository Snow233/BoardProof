"""Create a reproducible ZIP from the committed public BoardProof tree."""
from pathlib import Path
import argparse
import hashlib
import subprocess
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def main():
    parser = argparse.ArgumentParser(description="Package the committed public BoardProof release")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if run("git", "status", "--porcelain"):
        raise SystemExit("工作区有未提交文件，请先提交后再打包")
    short = run("git", "rev-parse", "--short=12", "HEAD")
    prefix = f"BoardProof-{short}/"
    output = args.output or ROOT / "build" / f"BoardProof-{short}.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    archive = subprocess.check_output(["git", "archive", "--format=tar", "HEAD"], cwd=ROOT)
    with tempfile.TemporaryDirectory(prefix="boardproof-package-") as temp:
        tar = Path(temp) / "tree.tar"
        tar.write_bytes(archive)
        with subprocess.Popen(["tar", "-tf", str(tar)], stdout=subprocess.PIPE, text=True) as proc:
            entries = [line.rstrip("\n") for line in proc.stdout]
        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for name in entries:
                if name.endswith("/"):
                    continue
                data = subprocess.check_output(["git", "show", f"HEAD:{name}"], cwd=ROOT)
                zf.writestr(prefix + name, data)
            manifest = "\n".join(sorted(prefix + name for name in entries if not name.endswith("/"))) + "\n"
            zf.writestr(prefix + "PACKAGE-MANIFEST.txt", manifest.encode())
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    print(f"{output}\nSHA-256 {digest}\nfiles {len(entries)}\ncommit {short}")


if __name__ == "__main__":
    main()
