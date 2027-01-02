# How the numbers are made

3,800 PyPI and npm packages, 1,900 from each, looked up once on 2 January 2027. One of them is in two sets. No package was downloaded or installed.

| Set | For each registry | Where the names come from |
|---|---|---|
| Reported | 1,000 | Reported as malicious in [ossf/malicious-packages](https://github.com/ossf/malicious-packages) (Apache-2.0) |
| Small | 500 | Any package that isn't reported and isn't in the popular list: every PyPI name, and npm names from [download-counts](https://github.com/nice-registry/download-counts) (MIT) |
| Popular | 200 | The popular list that ships with the tool |
| Made up | 200 | Real names with a mistake made by `names.py`: words swapped, a word added or dropped, a letter missing |

Names are picked by a hash, not by hand, and another hash puts each one in the tuning half or the test half. The thresholds were chosen on the tuning half. The test half has been looked up but not scored; that happens once, on day 8.

The reported names come from the same place as the tool's "reported as malicious" rule. So that rule is **off** in every number here.

## What the tuning half says

| | PyPI | npm |
|---|---|---|
| Reported names the lookalike rule would catch on day one | 41 of 515 (8.0%) | 3 of 479 (0.6%) |
| Small, honest packages called a lookalike | 2 of 234 (0.9%) | 1 of 259 (0.4%) |
| Small, honest packages stopped or asked about, for any reason | 8 of 234 (3.4%) | 18 of 259 (6.9%) |
| Popular packages stopped or asked about | 0 of 80 | 3 of 94 (all deprecated) |
| Made-up names where the suggestion is the real one | 53 of 104 (51%) | 64 of 94 (68%) |
| Made-up names where the suggestion is another package | 7 of 104 (7%) | 6 of 94 (6%) |

**Most malware doesn't copy a famous name**, so the lookalike rule alone catches little of it. Many of the npm reports are spam with random names. For those, the tool depends on the registry having removed the package or on the report itself: of the 479 npm names, 135 can still be installed today, and without the report the tool would say `ok` to 133 of them.

## What was chosen

| Threshold | Was | Now | Why |
|---|---|---|---|
| Popular names compared | 5,000 | 10,000 | PyPI catches go from 31 to 45 at five letters |
| Shortest name compared | 5 letters | 6 | PyPI false alarms go from 6 to 2, and catches from 45 to 41. On npm it costs 2 of 5 catches |
| "New" | 90 days | 30 | 90 days flags 18 of 234 small PyPI packages, 30 flags 4 |
| "Rarely used" | 1,000 a week | the same | Anything from 500 to 10,000 flags the same 1 of 259 on npm. PyPI has no download counts here |

Allowing two wrong letters in longer names was tried too. It added one or two catches, so it was left out.

## What these numbers can't say

- **Whether 30 days is long enough.** That needs the time between a package appearing and being reported. npm resets the date when it puts up a placeholder, and PyPI removes it, so it can't be worked out from here. 30 was chosen on false alarms only.
- **How often new npm packages are flagged.** The npm list of names is from September 2026, so nothing in the sample is new.
- **Small differences.** 2 of 234 and 4 of 234 could be luck.
- **Names an AI would make up.** These mistakes came from a script.

## Run it again

```
uv run python benchmark/score.py            # the table above, no network
uv run python benchmark/score.py --sweep    # other thresholds
```

`names.py` and `collect.py` build the data. Running them again gives a different date and slightly different packages.
