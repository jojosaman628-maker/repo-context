# repo-context

Pack a repository, or just the changes in a pull request, into one Markdown file for ChatGPT, Codex and other LLMs.

## Features

- One structured file with a file list and fenced code blocks
- `--diff` mode for code review
- Secret scanning by file name and content
- Token counts for the largest files and the total
- Respects `.gitignore` (in git repositories) and `.contextignore`

## Installation

Requires Python 3.9+. Git is needed for `--diff` and `.gitignore` support.

```bash
pip install "repo-context[tokens] @ git+https://github.com/jojosaman628-maker/repo-context.git"
```

The `tokens` extra installs `tiktoken` for `o200k_base` counts. Without it, counts are estimates.

## Usage

```bash
repo-context                        # pack the current folder into context.md
repo-context path/to/project -o out.md
repo-context --compact              # drop blank lines and trailing spaces
repo-context --max-tokens 100000    # write nothing if the result is larger
```

## Review a pull request with `--diff`

```bash
repo-context --diff main
```

The output contains the patch since the merge base with `main`, including uncommitted changes to tracked files, followed by the full text of changed and new untracked files.

## Secret scanning

Files are skipped when:

- the name looks sensitive (`.env`, `*.pem`, `id_rsa*`, `service-account.json`, `.ssh/` and more), or
- the content matches a common key format, private key, credential URL or quoted hard-coded password or token.

In `--diff` mode, the patch is scanned too. Files skipped because of their content are listed in the terminal.

**This is a safety net, not a guarantee.** Unquoted or unusual secrets can slip through. Review the output, or scan it with a dedicated tool such as `gitleaks`, before sharing it.

## Ignoring files

Add glob patterns to `.contextignore`, one per line. `!` negation is not supported.

```
docs/
*.csv
```

Lock files, minified files, SVGs, files over 500 KB, binary files and folders such as `node_modules`, `build`, `dist` and `target` are always skipped.

## Development

```bash
pip install -e . pytest
pytest
```

## License

[MIT](LICENSE)
