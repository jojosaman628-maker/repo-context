import subprocess

from repo_context.cli import main


def test_packs_code_and_skips_secrets(tmp_path):
    (tmp_path / "app.py").write_text("print('hi')\n")
    (tmp_path / ".env").write_text("TOKEN=abc123\n")
    (tmp_path / "skip.txt").write_text("ignored-content\n")
    (tmp_path / ".contextignore").write_text("skip.txt\n")
    out = tmp_path / "context.md"
    assert main([str(tmp_path), "-o", str(out)]) == 0
    text = out.read_text()
    assert "print('hi')" in text
    assert "abc123" not in text and "ignored-content" not in text


def test_max_tokens(tmp_path):
    (tmp_path / "a.txt").write_text("x" * 1000)
    out = tmp_path / "context.md"
    assert main([str(tmp_path), "-o", str(out), "--max-tokens", "5"]) == 1
    assert not out.exists()


def test_diff_only_changes_and_no_secrets(tmp_path):
    def git(*args):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)

    (tmp_path / "same.py").write_text("unchanged_marker\n")
    (tmp_path / "app.py").write_text("old\n")
    (tmp_path / ".env").write_text("A=1\n")
    git("init")
    git("add", "-A", "-f")
    git("commit", "-m", "init")
    (tmp_path / "app.py").write_text("new_line\n")
    (tmp_path / ".env").write_text("A=topsecret\n")
    (tmp_path / "added.py").write_text("added_marker\n")
    out = tmp_path / "context.md"
    assert main([str(tmp_path), "--diff", "HEAD", "-o", str(out)]) == 0
    text = out.read_text()
    assert "+new_line" in text and "added_marker" in text
    assert "topsecret" not in text and "unchanged_marker" not in text


def test_uppercase_secret_bom_ignore_and_new_outdir(tmp_path):
    (tmp_path / ".ENV").write_text("A=topsecret\n")
    (tmp_path / "skip.txt").write_text("ignored-content\n")
    (tmp_path / ".contextignore").write_text("skip.txt\n", encoding="utf-8-sig")
    out = tmp_path / "new" / "context.md"
    assert main([str(tmp_path), "-o", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert "topsecret" not in text and "ignored-content" not in text


def test_secrets_inside_files_are_skipped(tmp_path):
    fakes = {
        "a.py": "k = '" + "sk-" + "a" * 30 + "'",
        "b.py": "db_" + 'password = "hunter2hunter2"',
        "c.txt": "postgres://user:" + "pw123456@host/db",
        "d.txt": "-----BEGIN " + "PRIVATE KEY-----",
        "prod.env": "X=leak_env",
        "service-account.json": '{"x": "leak_json"}',
    }
    for name, body in fakes.items():
        (tmp_path / name).write_text(body)
    (tmp_path / "ok.py").write_text("token = get_token()\n")
    out = tmp_path / "context.md"
    assert main([str(tmp_path), "-o", str(out)]) == 0
    text = out.read_text()
    assert "get_token" in text
    for body in fakes.values():
        assert body not in text
