# ploody · experimental Linux x86-64 build

Requires glibc 2.34 or newer. No Python, compiler or network needed.
From this directory, run the binary directly or install it for your user:

```sh
install -Dm755 ploody "$HOME/.local/bin/ploody"
export PATH="$HOME/.local/bin:$PATH"
ploody --cli examples/clean.py       # SUPPORTED, exit 0
ploody --cli examples/demo.py        # SUPPORTED, exit 1 (two intentional errors)
ploody --cli examples/unsupported.py # UNSUPPORTED, exit 3
```

The demo assigns an Animal to a Cat variable and passes an Animal to a
function expecting a Cat. Look for errors on lines 7 and 8.
Try `ploody --cli path/to/file.py` or pass multiple explicit .py or .pyi files.
Diagnostics go to stdout; the support marker goes to stderr.
With SUPPORTED, exit 0 means no errors (notes may still appear) and exit 1
means type errors. UNSUPPORTED with exit 3 means **no result** for the entire
check, including unreadable files or unsupported dependencies. Even supported
cases can be wrong. Keep mypy as the authority; local import support is limited.

See REVISION for the [source](https://github.com/abhirupghosh/ploody) commit,
LICENSE for ploody's MIT terms and licenses/ for Blood and third-party notices.
