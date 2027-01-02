# Architecture

## Context

AI coding tools sometimes make up package names. Attackers register those names, so the next person who trusts the same suggestion installs their code (slopsquatting). The older version is a lookalike name, such as `crossenv` for `cross-env`.

This answers one question before a package gets in: is it real, is it the one I meant, and is it safe to add? It works for PyPI and npm, in two places:

- **On your machine:** a command to run before you install.
- **On a pull request:** a GitHub check on the packages that PR adds.

**The question it answers with numbers:** how many bad packages does it stop, and how often does it get in the way of a good one?

## What exists already (checked 30 Dec 2026)

| Tool | Does well | What's missing |
|---|---|---|
| [SlopSquatShield](https://github.com/agivanttechnologies/SlopSquatShield) (96 stars, Apache-2.0) | Hooks that stop an agent's install; npm, PyPI, Maven | The README gives no catch rate or false-alarm rate. Two warnings add up to a block, so a new, small, honest package may be blocked |
| [sloppy-joe](https://github.com/brennhill/sloppy-joe) (34 stars, Apache-2.0) | Deep lockfile checks in many languages | Its [post on evaluating itself](https://github.com/brennhill/sloppy-joe/blob/main/docs/blog/2026-04-03-how-sloppy-joe-evaluates-itself.md) is about scanning its own dependencies, not how many fakes it catches |
| [dependency-review-action](https://github.com/actions/dependency-review-action) (GitHub's own) | Checks a PR's new dependencies for known vulnerabilities and licences | Names. In [one trial](https://github.com/AnoushahWasif/package-check/pull/18) (v5.0.1, 2 Jan 2027) it warned about an old Django, but listed `reqeusts`, `crossenv` and `expresss` without a warning. Use both: it also reads lockfiles and licences, which this doesn't |

So the better version is not more checks. It's **a check that is measured**, compared with SlopSquatShield on the same packages, and that suggests the package you probably meant. The code is written from scratch; nothing is copied.

## How it fits with my other projects

- [vuln-triage](https://github.com/AnoushahWasif/vuln-triage) ranks problems in a lockfile you already have. This runs before a package gets in.

## Components

```mermaid
flowchart LR
    D[Developer] -->|package-check| L[Command line]
    G[Pull request] --> W[GitHub Action<br/>packages the PR adds]
    L --> V[Validate the name]
    W --> V
    V --> F[Fetch facts]
    F --> P[(PyPI / npm)]
    F --> O[(OSV: malicious<br/>and vulnerable)]
    F <--> C[(SQLite cache)]
    F --> R[Rules]
    T[Popular names list<br/>shipped with a date] --> R
    R --> X[Table, JSON,<br/>PR annotations, exit code]
```

| Command | What it does |
|---|---|
| `package-check pypi requests` | Checks one package, or several |
| `package-check command "npm install left-pad"` | Checks each package in an install command. The command is read, never run |
| `package-check changes BASE` | The same for every such file changed since a commit. The GitHub check uses this |
| `package-check diff OLD NEW` | Checks packages in the new `requirements.txt`, `pyproject.toml` or `package.json` that weren't in the old one, or that ask for another version |

Each result is `ok`, `ask a person`, `do not install` or `could not check`, with the reasons and the name you probably meant.

| Exit code | Meaning |
|---|---|
| 0 | Everything is ok |
| 1 | At least one `do not install` |
| 2 | At least one `ask a person`, nothing worse |
| 3 | Something couldn't be checked, nothing worse |
| 64 | Wrong arguments or an unreadable file |
| 70 | The tool crashed. Python would exit with 1, which here would look like an answer |

The GitHub check fails on 1 and shows a warning for 2 and 3. A setting makes those fail too.

## Rules (first version)

| Finding | Verdict |
|---|---|
| Listed as malicious in OSV | do not install |
| Name or version doesn't exist | do not install, with the closest real name |
| npm has replaced the package with an empty placeholder | do not install |
| Close to a popular name, and new or rarely used | ask a person, naming the popular one |
| Version has known vulnerabilities | ask a person, with the fixed version |
| Brand new, or deprecated | ask a person |
| A source didn't answer | could not check, **never** `ok` |

The worst finding wins, in the order `do not install`, `ask a person`, `could not check`, `ok`. Every reason is returned, so a silent source still shows next to a worse finding.

Thresholds are set on a tuning set, then frozen before the test set is scored once.

## Measuring it

| Set | Source |
|---|---|
| Bad | Names from [ossf/malicious-packages](https://github.com/ossf/malicious-packages) (Apache-2.0). Names and dates only; no malware is downloaded |
| Good, popular | Top PyPI and npm packages |
| Good, small | A random sample of low-download packages that aren't reported. This is where false alarms will show |
| Made up | Names that don't exist, close to real ones |

Two traps to handle, not hide:
- **The malicious list is also one of the rules.** Scoring with it on would mark its own homework, so the headline number is with that rule **off**.
- **Most malicious packages have been taken down**, so today they look like "doesn't exist". Those are reported on their own, and the lookalike rule is scored on the name alone.

The data, the thresholds and what each one costs are in [benchmark/README.md](../benchmark/README.md).

## Decisions

| Decision | Choice | Why |
|---|---|---|
| Language | Python 3.12, httpx, uv | Same stack as my other tools |
| Model in the verdict | None | Rules can be tested, and package text can't talk them round |
| Cost | Free, no keys | PyPI, npm and OSV answered without a key on 30 Dec |
| Download counts | npm's API; for PyPI, only membership of the popular list | PyPI's own API doesn't give useful counts |
| npm's full record | Fetched only under 100,000 downloads a week | It's 32 MB for a package like `next`, and only needed for the package's age |
| OSV questions | Always about one version, unless the package is gone | Without a version, a good package with one hijacked release looks malicious |
| Version ranges | Worked out here, the way pip and npm do | npm's registry only answers for exact versions. The npm matcher gave the same answers as npm's own code on 80,000 random ranges. Python and Node requirements aren't looked at, so pip may pick an older version than the one checked |
| Popular names | 10,000 for each registry, shipped with their date | PyPI's come from ClickHouse's public dataset, npm's from [npm-high-impact](https://github.com/wooorm/npm-high-impact) (MIT). `tools/popular_names.py` rebuilds both |
| What counts as close | One slip of a letter, different separators, or an added word like `python-` or `-js` | Cheap to check and easy to explain. Two slips would catch more fakes and more honest packages |
| Where it reports on a PR | Annotations and the job summary, no comment | Needs only read access, so it also works on PRs from forks |
| Existing packages | Not checked, only what the PR adds | Old projects would drown in warnings; `vuln-triage` covers those |

## Threat model (STRIDE)

| Threat | Example | Answer |
|---|---|---|
| Spoofing | A fake registry reply | HTTPS only, fixed hosts, no redirects to other hosts |
| Tampering | Someone edits the cache to say `ok` | Cache in the user's folder; a day at most, an hour for malware reports and names nobody owns. Someone who can edit that folder can still change an answer |
| Repudiation | "It told me it was fine" | Every answer has its reasons, sources and time |
| Information disclosure | A private package name sent to a public registry | A setting for private prefixes, which are never sent |
| Denial of service | A huge or slow reply | Size limit, timeouts, limited retries; ends as `could not check` |
| Elevation of privilege | A PR's file or package name runs a command in CI | Files are read as data, nothing is installed, inputs go through env and never into shell text, names are validated first |
| Tampering | A PR turns the check off | The only settings are in the workflow file, and a PR can edit that, so changes to `.github/` need a review. No other file in the PR can change how it runs: it runs from the action's own folder |
| Tampering | A package name fakes a line in the CI log | Control characters are refused, and output is escaped for GitHub |

## Not included

- A made-up name that somebody registered long ago, isn't close to a popular one and was never reported. `react-codeshift` is one, and it comes out `ok`.
- Reading a package's code for malware. A real package with a hijacked release will pass until OSV lists it.
- Lockfiles, so a PR that only changes `package-lock.json` or `uv.lock` isn't checked, and neither are packages that other packages bring in.
- Other ecosystems, hosting, an MCP server.

## Plan-days

| Day | Work |
|---|---|
| 1 | Repo, CI, first design, the verdict type (done) |
| 2 | Name rules for PyPI and npm, install-command parser |
| 3 | PyPI, npm and OSV clients, cache, failure cases |
| 4 | Rules and verdicts, popular-names list |
| 5 | Command line: table, JSON, exit codes |
| 6 | `diff` and the GitHub Action, tested on a real PR |
| 7 | Benchmark data, thresholds on the tuning set |
| 8 | Test set scored once, SlopSquatShield on the same packages |
| 9 | README, demo, v0.1.0 |
