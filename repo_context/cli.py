"""Pack a repository into one Markdown file for LLMs."""
import argparse
import fnmatch
import os
import re
import subprocess
import sys
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", "target"}
SECRETS = [".env", ".env.*", "*.pem", "*.key", "*.p12", "id_rsa*", "id_ed25519*", ".npmrc", ".pypirc", "credentials*", "secrets.*",
           "*.env", ".envrc", ".netrc", ".git-credentials", "*.pfx", "*.jks", "*.keystore", "*.tfstate*", "*.tfvars",
           "*service*account*.json", "secrets/", ".ssh/", ".aws/"]
# Known key formats and obvious hard-coded values. Not exhaustive.
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY"
    r"|\bsk-[A-Za-z0-9_-]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}|\bgithub_pat_\w{30,}"
    r"|\bAKIA[0-9A-Z]{16}|\bAIza[\w-]{35}|\bxox[abprs]-[A-Za-z0-9-]{10,}"
    r"|[a-z]+://[^\s/:@'\"]+:[^\s/@'\"]+@"
    r"|(?i:(?:password|passwd|secret|token|api_?key)\w*[\"']?\s*[:=]\s*[\"'][^\"'\s]{8,}[\"'])")
NOISE = ["*.lock", "package-lock.json", "pnpm-lock.yaml", "*.min.js", "*.map", "*.svg", "context.md"]
MAX_BYTES = 500_000


def list_files(root):
    """Use git when possible so .gitignore is respected."""
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, check=True).stdout
        return sorted(os.fsdecode(p) for p in out.split(b"\0") if p)
    except (OSError, subprocess.CalledProcessError):
        found = []
        for base, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            found += [(Path(base) / f).relative_to(root).as_posix() for f in files]
        return sorted(found)


def matches(rel, patterns):
    parts = rel.split("/")
    for pat in patterns:
        if pat.endswith("/"):
            if any(fnmatch.fnmatch(d, pat[:-1]) for d in parts[:-1]):
                return True
        elif fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(parts[-1], pat):
            return True
    return False


def load_ignore(root):
    path = root / ".contextignore"
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [l.strip() for l in lines if l.strip() and not l.startswith("#")]


def counter():
    try:
        import tiktoken
        enc = tiktoken.get_encoding("o200k_base")
        return (lambda s: len(enc.encode(s, disallowed_special=()))), "o200k_base"
    except Exception:
        return (lambda s: (len(s.encode("utf-8")) + 3) // 4), "estimate"


def git(root, *args):
    return subprocess.run(["git", "--literal-pathspecs", "-c", "core.quotepath=false", "-C", str(root), *args], capture_output=True, check=True).stdout


def changes(root, base, output):
    """Changed paths and their patch since the merge base with `base`, filtered like normal files."""
    start = git(root, "merge-base", base, "HEAD").decode().strip()
    opts = ["diff", "--no-renames", "--no-ext-diff", "--no-textconv", "--relative"]
    names = git(root, *opts, "--name-only", "-z", start, "--")
    names += git(root, "ls-files", "-z", "--others", "--exclude-standard")
    ignore = SKIP_DIRS_PATTERNS + NOISE + load_ignore(root)
    paths = sorted({os.fsdecode(n) for n in names.split(b"\0") if n})
    paths = [p for p in paths if not matches(p.lower(), SECRETS) and not matches(p, ignore) and (root / p).resolve() != output]
    patches = []
    for path in paths:
        part = git(root, *opts, start, "--", path).decode("utf-8", "replace")
        current = root / path
        now = current.read_text("utf-8", "replace") if current.is_file() and not current.is_symlink() else ""
        if SECRET_TEXT.search(part) or SECRET_TEXT.search(now):
            print(f"skipped from diff (possible secret): {path}", file=sys.stderr)
        else:
            patches.append(part)
    return paths, "".join(patches)


def collect(root, output=None, compact=False, only=None):
    ignore = SKIP_DIRS_PATTERNS + NOISE + load_ignore(root)
    for rel in (list_files(root) if only is None else only):
        path = root / rel
        if path.is_symlink() or not path.is_file() or path.resolve() == output:
            continue
        if matches(rel.lower(), SECRETS) or matches(rel, ignore) or path.stat().st_size > MAX_BYTES:
            continue
        data = path.read_bytes()
        if b"\0" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if SECRET_TEXT.search(text):
            print(f"skipped (possible secret): {rel}", file=sys.stderr)
            continue
        if compact:
            text = "\n".join(l.rstrip() for l in text.splitlines() if l.strip())
        yield rel, text


SKIP_DIRS_PATTERNS = [d + "/" for d in SKIP_DIRS]


def render(files, patch=""):
    out = ["# Repository context", "", "## Files", ""] + [f"- {rel}" for rel, _ in files]
    sections = [(rel, Path(rel).suffix.lstrip("."), text) for rel, text in files]
    if patch:
        sections.insert(0, ("Diff", "diff", patch))
    for title, lang, text in sections:
        longest = max((len(m) for m in re.findall(r"`{3,}", text)), default=2)
        fence = "`" * (longest + 1)
        out += ["", f"## {title}", "", fence + lang, text.rstrip("\n"), fence]
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", nargs="?", default=".")
    ap.add_argument("-o", "--output", default="context.md")
    ap.add_argument("--compact", action="store_true", help="drop blank lines and trailing spaces")
    ap.add_argument("--max-tokens", type=int, help="fail if the result is larger")
    ap.add_argument("--diff", metavar="BASE", help="only changes since BASE (e.g. main), plus the patch")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not root.is_dir():
        ap.error(f"not a directory: {root}")
    output = Path(args.output).resolve()
    only, patch = None, ""
    if args.diff:
        try:
            only, patch = changes(root, args.diff, output)
        except (OSError, subprocess.CalledProcessError):
            ap.error(f"git diff failed: is this a git repository and does '{args.diff}' exist?")
    files = list(collect(root, output, args.compact, only))
    result = render(files, patch)
    count, method = counter()
    total = count(result)
    for n, rel in sorted(((count(t), r) for r, t in files), reverse=True)[:10]:
        print(f"{n:>8}  {rel}", file=sys.stderr)
    print(f"{len(files)} files, {total} tokens ({method})", file=sys.stderr)
    if args.max_tokens and total > args.max_tokens:
        print("over --max-tokens, nothing written", file=sys.stderr)
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(result, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
