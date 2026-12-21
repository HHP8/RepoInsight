# CLI reference

This reference covers the 1.2.1 maintenance candidate. New reports identify tool
1.2.1. The candidate reads saved reports from 1.0.0, 1.1.0, 1.2.0 and 1.2.1 with
contracts 1.0. Upgrade strict readers or their packaged schemas before upgrading
producers. Unknown future versions are rejected.

Use the [source checkout setup](../README.md#development-from-a-source-checkout)
for the candidate or the [published installation](../README.md#install) for 1.2.0.

## `repoinsight analyze SOURCE`

Analyze a local directory or public GitHub HTTPS URL without making an AI request.
Local analysis does not need network access. A public GitHub URL requires both
Git and network access. Outputs are `repoinsight-report.json` and/or
`repoinsight-report.html` in `--output` (default `repoinsight-report/`, with both
formats by default unless configuration overrides it).

| Option | Meaning |
|---|---|
| `--output PATH` | Output directory |
| `--format json|html|all` | Selected report formats |
| `--fail-under 0..100` | Minimum stored overall score. Overrides `ci.fail_under`. |
| `--config PATH` | Explicit TOML configuration |
| `--exclude PATTERN` | Repeatable Git-style exclusion |
| `--max-file-bytes N` | Per-file read limit |
| `--max-files N` | Inventory count limit |
| `--max-source-bytes N` | Total source-byte limit |
| `--timeout SECONDS` | Overall analysis deadline |
| `--enable-rule ID` | Repeatable rule enable override |
| `--disable-rule ID` | Repeatable rule disable override |

On an otherwise successful scan, a stored overall score below the parsed
floating-point floor returns 10 after writing the selected reports. The floor is
used directly and equality passes. A numeric partial score uses the same check.
An unavailable score does not trigger exit 10. See [scoring](scoring.md) for how
RepoInsight rounds the score and assigns the rating.

Examples:

```console
repoinsight analyze . --output reports --format all
repoinsight analyze . --config team.toml --exclude generated/
repoinsight analyze https://github.com/pypa/sampleproject --fail-under 75
```

## `repoinsight rules`

List every stable rule with category, severity, default deduction, cap, default state, and title.

## `repoinsight explain RULE_ID`

Show evidence, scoring, limitations, and remediation for one rule.

```console
repoinsight explain RI-SEC-001
```

## `repoinsight version`

Print the package and public JSON Schema versions.

## `repoinsight enrich REPORT` (experimental)

Explain an existing v1 JSON report without reading or executing current repository
source. Introduced in 1.1.0, it is included in the published 1.2.0 package; no
checkout or older installation is needed. Require exactly one consent mode and
an explicit model. `MODEL_ID` is a placeholder: choose an accessible OpenAI
Responses API model supporting Structured Outputs. Preview checks identifier
syntax, not model availability or account access.

| Option | Meaning |
|---|---|
| `--preview` | Print the exact OpenAI JSON request without sending it; no key or AI extra needed |
| `--send` | Explicitly authorize transmission to the fixed OpenAI HTTPS endpoint |
| `--model MODEL_ID` | Required in both modes; choose a Responses API model with Structured Outputs |
| `--output PATH` | Separate AI output directory; default `repoinsight-ai` |
| `--max-findings 0..20` | Maximum findings selected; default 20 |
| `--max-input-tokens 1..32000` | Conservative input estimate limit; default 8000 |
| `--max-output-tokens 1..4000` | Provider output limit; default 1500, including reasoning tokens where applicable |
| `--timeout 1..120` | Transport timeout and checked request deadline; default 30 seconds across at most two attempts |

The input report is capped at 16 MiB and validated against the existing schema.
Input estimates conservatively count one token per UTF-8 byte of the entire request
plus overhead. They are deliberately larger than typical tokenizer counts. Lower
priority findings and then metrics are dropped until the request fits; omission
counts are shown. A budget too small for the fixed envelope fails with code 20.
Output text and the full provider response are bounded and validated.

Offline preview (no key, HTTPX dependency or provider request):

```console
repoinsight enrich reports/repoinsight-report.json --preview --model MODEL_ID
```

Optional paid send, only after reviewing the preview and completing the
[live setup](examples/ai-guidance.md#optional-live-send):

```console
repoinsight enrich reports/repoinsight-report.json --send --model MODEL_ID --output ai-reports
```

Preview's standard output is machine-readable JSON; estimates go to standard error.
With identical report bytes and options, preview shows the same request body that
send uses. Changing the file/options changes the request. Authorization headers
are never printed. Send reads only `OPENAI_API_KEY` from the process environment;
literal-key flags, TOML AI settings, endpoint overrides, and automatic source uploads
are unsupported. Before sending, install the optional dependencies in the same
environment with `python -m pip install --upgrade "repoinsight[ai]"` and supply
`OPENAI_API_KEY` through the local process environment. Live requests can cost
money and fail after spending tokens; see [budgets and retries](examples/ai-guidance.md#budgets-retries-and-troubleshooting).

Send outputs under `--output` (default `repoinsight-ai/`) are
`repoinsight-ai.json` and `repoinsight-ai.html`, each bound to the exact
base report hash. The original report is never overwritten. AI status, usage when
available, omitted evidence, timestamps, revision, and limitations are recorded.
No current-source verification is performed. A sanitized failed-status record is
written when possible for provider or guidance-validation failures; invalid usage
does not send a request. Output failure takes code 23. AI output is advisory and
does not affect `analyze --fail-under`, modify source or run tests. Preview prints
the request; it does not produce AI guidance sidecars.

<a id="repoinsight-compare-beforejson-afterjson-120"></a>

## `repoinsight compare BEFORE.json AFTER.json`

The offline comparison command reads saved v1 reports without repository
scans or AI. It is not in the published 1.1.0 release. `--format terminal|json`
defaults to terminal. Without `--output`, stdout contains the selected format;
JSON is exactly one document with no progress messages. `--output PATH` writes
atomically to a file instead, with empty stdout. Inputs are capped at 16 MiB each.
Input aliases, including symlinks/hardlinks, cannot be output destinations.

Exact multiset matching shows finding/attribute/suppression changes, scores,
coverage and compatibility warnings. Success is 0, invalid input/options 20,
output failure 23; no fail-on-regression policy. See [comparison](comparison.md)
and [examples](examples/report-comparison.md) for the independent contract/limits.

```console
repoinsight compare before.json after.json
repoinsight compare before.json after.json --format json --output comparison.json
```

## Exit codes

| Code | Meaning |
|---:|---|
| 0 | Success |
| 10 | Stored overall score below the effective floor |
| 20 | Invalid usage or configuration |
| 21 | Acquisition failure |
| 22 | Analysis failure |
| 23 | Report validation or write failure |
| 24 | AI provider/enrichment failure |
| 130 | Interrupted |

Diagnostics are concise, non-color-dependent, and redacted. Analyzer failures normally produce a partial report rather than exit code 22.
