# package-check

**Work in progress.** Checks a PyPI or npm package before you install it, or before a pull request adds it: is it real, is it the one I meant, and is it safe to add?

AI coding tools sometimes make up package names, and attackers register those names with bad code inside. Tools that check for this exist, but the ones I looked at don't say how many bad packages they catch or how often they stop a good one. This one will be measured on both.

The checks and rules are written, but there is no way to run them yet. The design and threat model are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## License

[MIT](LICENSE)
