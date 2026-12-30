# Architecture

## Context

AI coding agents sometimes make up package names. Attackers register those names, so the next agent that makes the same mistake installs their code (slopsquatting). The older version is a lookalike name, such as `crossenv` for `cross-env`.

This is an MCP connector Claude asks before it installs anything: "is this package real, is it the one I meant, and is it safe to add?" It answers for PyPI and npm.

**The question it answers with numbers:** how many bad packages does it stop, and how often does it get in the way of a good one?

## What exists already (checked 30 Dec 2026)

| Tool | Does well | What's missing |
|---|---|---|
| [SlopSquatShield](https://github.com/agivanttechnologies/SlopSquatShield) (96 stars, Apache-2.0) | Hooks that stop an agent's install; npm, PyPI, Maven | The README gives no catch rate or false-alarm rate. Two warnings add up to a block, so a new, small, honest package may be blocked |
| [sloppy-joe](https://github.com/brennhill/sloppy-joe) (34 stars, Apache-2.0) | Deep lockfile checks in many languages | A command for builds, not a connector. Its [post on evaluating itself](https://github.com/brennhill/sloppy-joe/blob/main/docs/blog/2026-04-03-how-sloppy-joe-evaluates-itself.md) is about scanning its own dependencies, not how many fakes it catches |
| [osv-mcp](https://github.com/StacklokLabs/osv-mcp) (47 stars, Apache-2.0) | A connector for known vulnerabilities | Only looks up OSV. Doesn't judge whether a name is a fake |

So the better version is not more checks. It's **a connector that is measured**, compared with SlopSquatShield on the same packages, and that suggests the package you probably meant. The code is written from scratch; nothing is copied.

## How it fits with my other projects

- [vuln-triage](https://github.com/AnoushahWasif/vuln-triage) ranks problems in a lockfile you already have. This runs before a package gets in.
- [mcp-security-scanner](https://github.com/AnoushahWasif/mcp-security-scanner) gets run on this connector in CI.

## Components

```mermaid
flowchart LR
    A[Claude] -->|name, ecosystem, version| S[MCP server<br/>2 read-only tools]
    S --> V[Validate the name]
    V --> F[Fetch facts]
    F --> P[(PyPI / npm)]
    F --> O[(OSV: malicious<br/>and vulnerable)]
    F <--> C[(SQLite cache)]
    F --> R[Rules]
    T[Popular names list<br/>shipped with a date] --> R
    R -->|verdict + reasons| S
```

| Tool | Returns |
|---|---|
| `check_package(ecosystem, name, version?)` | `ok`, `ask a person`, `do not install` or `could not check`, the reasons, and the likely intended name |
| `check_install_command(command)` | The same for each package in `pip install ...`, `uv add ...`, `npm install ...`. The command is parsed, never run |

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

## Decisions

| Decision | Choice | Why |
|---|---|---|
| Language | Python 3.12, official `mcp` SDK, httpx, uv | Same stack as my other tools |
| Model in the verdict | None | Rules can be tested, and package text can't talk them round |
| Cost | Free, no keys | PyPI, npm and OSV answered without a key on 30 Dec |
| Download counts | npm's API; for PyPI, only membership of the popular list | PyPI's own API doesn't give useful counts |
| npm's full record | Fetched only under 100,000 downloads a week | It's 32 MB for a package like `next`, and only needed for the package's age |
| OSV questions | Always about one version, unless the package is gone | Without a version, a good package with one hijacked release looks malicious |
| Popular names | 10,000 for each registry, shipped with their date | PyPI's come from ClickHouse's public dataset, npm's from [npm-high-impact](https://github.com/wooorm/npm-high-impact) (MIT). `tools/popular_names.py` rebuilds both |
| What counts as close | One slip of a letter, different separators, or an added word like `python-` or `-js` | Cheap to check and easy to explain. Two slips would catch more fakes and more honest packages |
| Blocking | Advises only in v1; a Claude Code hook is a later step | A connector can be ignored by the model, and the README has to say so |

## Threat model (STRIDE)

| Threat | Example | Answer |
|---|---|---|
| Spoofing | A fake registry reply | HTTPS only, fixed hosts, no redirects to other hosts |
| Tampering | Someone edits the cache to say `ok` | Cache in the user's folder; a day at most, an hour for malware reports and names nobody owns. Someone who can edit that folder can still change an answer |
| Repudiation | "It told me it was fine" | Every answer has its reasons, sources and time |
| Information disclosure | A private package name sent to a public registry | A setting for private prefixes, which are never sent |
| Denial of service | A huge or slow reply | Size limit, timeouts, limited retries; ends as `could not check` |
| Elevation of privilege | Instructions hidden in a package description reach Claude | Descriptions are never returned, only facts from fixed fields |

## Not included

- A made-up name that somebody registered long ago, isn't close to a popular one and was never reported. `react-codeshift` is one, and it comes out `ok`.
- Reading a package's code for malware. A real package with a hijacked release will pass until OSV lists it.
- Other ecosystems, lockfile scans, hosting.

## Plan-days

| Day | Work |
|---|---|
| 1 | Repo, CI, this document, the verdict type |
| 2 | Name rules for PyPI and npm, install-command parser |
| 3 | PyPI, npm and OSV clients, cache, failure cases |
| 4 | Rules and verdicts, popular-names list |
| 5 | MCP server, tried from Claude |
| 6 | Benchmark data, thresholds on the tuning set |
| 7 | Test set scored once, SlopSquatShield on the same packages |
| 8 | README, demo, v0.1.0 |
