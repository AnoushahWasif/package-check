# package-check

**Work in progress.** Checks a PyPI or npm package before you install it, or before a pull request adds it: is it real, is it the one I meant, and is it safe to add?

AI coding tools sometimes make up package names, and attackers register those names with bad code inside. Tools that check for this exist, but the ones I looked at don't say how many bad packages they catch or how often they stop a good one. This one will be measured on both.

## Try it

It isn't released yet, so run it from a clone with [uv](https://docs.astral.sh/uv/):

```
$ uv run package-check npm express crossenv
ok               express 5.3.0 (npm)
do not install   crossenv 0.0.2-security (npm)
                 Reported as malicious: GHSA-c2m4-w5hm-vqjw.
                 npm holds this name with an empty package, as it does after removing malware or to keep a name back.
                 You probably meant cross-env.
```

- `package-check pypi requests==2.32.0` checks one version. `"django<2"` or `express@^4.0.0` checks the one pip or npm would pick, and no version means the newest.
- `package-check command "npm install express && pip install flask"` reads an install command. It never runs it.
- `package-check changes main` checks what your commits add to any `requirements.txt`, `pyproject.toml` or `package.json` since `main`. `package-check diff OLD NEW` does the same for two files.
- `--json` prints the same answer for a script.
- `--private acme-` keeps your own package names from being sent to PyPI, npm or OSV. `PACKAGE_CHECK_PRIVATE=acme-,@acme/` does the same.

In PowerShell, put quotes around scoped names: `'@types/node'`.

| Exit code | Meaning |
|---|---|
| 0 | everything is ok |
| 1 | at least one `do not install` |
| 2 | at least one `ask a person`, nothing worse |
| 3 | something couldn't be checked, nothing worse |
| 64 | wrong arguments, or a file or commit that isn't there |
| 70 | the tool itself crashed |

`ok` means nothing bad was found. It doesn't mean somebody has read the code.

Next are the measurements. The design and threat model are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## On pull requests

```yaml
on: pull_request
permissions:
  contents: read
jobs:
  package-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 2
          persist-credentials: false
      - uses: AnoushahWasif/package-check@main # no release yet; use a commit SHA
```

It checks only the packages the pull request adds or changes, puts a note on the line, and writes a table in the run's summary. It needs read access only, so it also works on pull requests from forks.

`do not install` fails the check. The rest are warnings, unless you set `fail-on` to `ask a person` or `could not check`. `private` takes the same prefixes as `--private`.

What it can't see: packages that only change in a lockfile, and packages your packages bring in. On `pull_request`, somebody who can edit the workflow file can also turn this off, so review changes to `.github/`.

## License

[MIT](LICENSE)
