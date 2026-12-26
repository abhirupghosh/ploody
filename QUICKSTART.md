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
Try `ploody --cli path/to/file.py` on one file at a time.
Diagnostics go to stdout; the support marker goes to stderr.
Exit 3 means **no result**, including unreadable files. Even supported
cases can be wrong. Keep mypy as the authority; this is not a project checker.

See REVISION for the [source](https://github.com/abhirupghosh/ploody) commit,
LICENSE for ploody's MIT terms and licenses/ for Blood and third-party notices.
