# logslim

[![CI](https://github.com/rfc1180/logslim/actions/workflows/ci.yml/badge.svg)](https://github.com/rfc1180/logslim/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Zero-dependency Python CLI to compress noisy build logs, test failures, JSON logs, and stack traces into compact, LLM-ready error summaries.

Designed for **AI coding agents** and developers who want to pipe verbose logs into an LLM without burning 80–95% of the context window on ANSI codes, repeated retries, timestamps, and `node_modules`/`site-packages` stack frames.

## Why logslim?

- **Zero dependencies** — pure Python standard library (`>=3.9`).
- **Strips ANSI & timestamps** — removes terminal color noise and noisy prefixes.
- **Deduplicates retries** — collapses repeated lines (even with changing UUIDs/hex addresses) into `... [x47]`.
- **Collapses vendor frames** — keeps your app frames, collapses `node_modules/`, `site-packages/`, and stdlib frames.
- **Compacts JSON logs** — turns bulky structured JSON lines into crisp `[ERROR] message (status=504, service=api)`.
- **Agent-ready JSON output** — `--json` returns clean summary stats, estimated token savings, and compressed lines.

## Install

```bash
# Try instantly without installing (requires uv)
uvx --from git+https://github.com/rfc1180/logslim.git logslim --help

# Or install permanently
pip install git+https://github.com/rfc1180/logslim.git@v0.1.0
```

Or run directly from source without installing:

```bash
PYTHONPATH=src python3 -m logslim.cli app.log --stats
```

## Quick Examples

Pipe test or build output directly:

```bash
pytest 2>&1 | logslim --errors-only --stats
```

Compress a Docker or CI log file into JSON for an AI agent:

```bash
logslim build.log --errors-only --max-lines 80 --json
```

Keep full context but deduplicate and collapse vendor frames:

```bash
cat server.log | logslim --stats
```

## Options

| Flag | Description |
| --- | --- |
| `-e, --errors-only` | Keep only error/exception blocks with surrounding context |
| `-C, --context N` | Context lines around each error in `--errors-only` mode (default: `2`) |
| `-m, --max-lines N` | Cap output lines, keeping head + tail (default: `200`, `0` = unlimited) |
| `--keep-timestamps` | Preserve leading timestamps |
| `--no-collapse-vendor` | Keep `node_modules` / `site-packages` stack frames |
| `--json` | Emit structured JSON with token-savings stats |
| `--stats` | Print line & estimated token reduction to `stderr` |

## Related

- [json2slim](https://github.com/rfc1180/json2slim) — compress huge nested JSON payloads for LLM context windows
- [tokencut](https://github.com/rfc1180/tokencut) — codebase LLM token-weight & context budget profiler

## License

MIT
