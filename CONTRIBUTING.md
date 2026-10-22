# Contributing to Bolo

Bug reports, fixes and ideas are welcome. Please open an issue first for larger changes.

## Development setup

```bash
git clone https://github.com/swayam555/bolo.git
cd bolo
sudo apt install python3-gi gir1.2-gtk-3.0 pipewire-bin   # Ubuntu; see docs/INSTALL.md for others
./install.sh                    # creates .venv, downloads models, installs the launcher
~/.local/bin/uv pip install --python .venv/bin/python pytest indic-transliteration   # for the tests
```

`bin/bolo` runs the code in this folder. After changing it, restart the background app with `bolo quit`.
`BOLO_DEBUG=1` adds extra logging.

## Tests

| Command | What | Time |
| --- | --- | --- |
| `.venv/bin/python -m pytest tests/test_formatter.py tests/test_hindi.py` | text rules | seconds |
| `.venv/bin/python -m pytest tests/test_engine.py tests/test_cloud.py tests/test_audio.py` | real models on recorded clips; online engine against a fake Groq server; microphone backends | ~6 min |
| `tests/run_isolated.sh` | **end to end**: the real app with real pointer clicks and key presses, in an invisible GNOME session | ~5 min |
| `tests/package/clean_install.sh 24.04` | installs `dist/*.deb` on a fresh Ubuntu image (no root, no Docker) | ~5 min |
| `tests/long/realtest.py --minutes 10` | 10-minute real-time session on real speech ([RESEARCH.md](docs/RESEARCH.md)) | ~11 min |

`tests/run_isolated.sh` starts its own headless gnome-shell, so nothing appears on your screen and nothing is typed
into your windows. Don't run `tests/test_e2e.py` directly on your desktop: it types for real.

The accuracy evaluations in `tests/long/` (`router_eval.py`, `cloud_eval.py`, …) use public datasets (FLEURS, Svarah,
MUCS) downloaded to `~/.cache/bolo-accent`. `cloud_eval.py` needs a Groq key.

Models load into RAM. On a machine with little memory, run the test files one at a time.

## Building the packages

```bash
packaging/build-deb.sh                 # → dist/bolo_<version>_all.deb
~/.local/bin/uv build --out-dir dist .  # → dist/bolo_dictation-<version>-py3-none-any.whl (+ sdist)
```

The version lives in `pyproject.toml`. The `.deb` installs its Python libraries from `packaging/requirements.lock`
(hash-pinned). Regenerate it after changing dependencies:

```bash
~/.local/bin/uv pip compile packaging/requirements.in --generate-hashes --universal --python-version 3.10 \
    -o packaging/requirements.lock
```

## Releasing

1. Bump `version` in `pyproject.toml`, and add a section to `CHANGELOG.md`.
2. Run all the tests above, including `clean_install.sh` for 24.04 and 22.04.
3. Build both packages, then `cd dist && sha256sum *.deb *.whl > SHA256SUMS.txt`.
4. `gh release create v<version> dist/*.deb dist/*.whl dist/SHA256SUMS.txt --notes-file <notes>`.

## Code style

- Plain Python 3.10+ and GTK 3; no new dependencies without a good reason. The online client uses only the standard library.
- Comments explain *why*. Keep functions small and names plain.
- Anything that changes recognition should come with a measurement on real speech (see `tests/long/`).
