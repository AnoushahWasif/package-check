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

- `package-check pypi requests==2.32.0` checks one version, or the newest if you don't name one.
- `package-check command "npm install express && pip install flask"` reads an install command. It never runs it.
- `--json` prints the same answer for a script.
- `--private acme-` keeps your own package names from being sent to PyPI, npm or OSV. `PACKAGE_CHECK_PRIVATE=acme-,@acme/` does the same.

In PowerShell, put quotes around scoped names: `'@types/node'`.

| Exit code | Meaning |
|---|---|
| 0 | everything is ok |
| 1 | at least one `do not install` |
| 2 | at least one `ask a person`, nothing worse |
| 3 | something couldn't be checked, nothing worse |
| 64 | wrong arguments |
| 70 | the tool itself crashed |

`ok` means nothing bad was found. It doesn't mean somebody has read the code.

**Not right yet:** a range like `django<2` is answered for the newest Django, not the one pip would pick.

Next is the pull request check, then the measurements. The design and threat model are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## License

[MIT](LICENSE)
