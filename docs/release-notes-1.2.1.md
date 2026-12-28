# RepoInsight 1.2.1 release notes

RepoInsight 1.2.1 documents how `analyze` applies a score floor,
makes the 20-case offline evaluation repeatable, and identifies the producing
tool and contracts in standalone HTML.

- A floor compares against the stored one-decimal overall score. Equality
  passes. A score of 80.2 is below a floor of 80.21, and selected reports are
  available after exit 10. The rating uses the unrounded score. A missing score
  does not trigger a threshold failure. See the [scoring guide](scoring.md).
- Evaluation preparation copies only the required fixture files. Local caches
  cannot add skips or change preview evidence. See the [evaluation guide](ai-evaluation.md).
- The HTML summary shows the report's producing RepoInsight version, report schema,
  and score contract. Rendering an older report displays its original producer.

The static and comparison schemas accept producer versions 1.0.0, 1.1.0,
1.2.0 and 1.2.1. Those saved reports also support offline enrichment preview.
Static, scoring, comparison and AI contracts stay at 1.0. Analyzer versions
stay at 1.0.0, and the AI prompt stays at 1.3. Update strict readers or their
packaged schemas before upgrading producers. Keep older saved reports for
comparison or rollback. See the [comparison guide](comparison.md).

RepoInsight 1.2.1 was released on [GitHub](https://github.com/HHP8/RepoInsight/releases/tag/v1.2.1)
on December 27, 2026 UTC and published to [production PyPI](https://pypi.org/project/repoinsight/1.2.1/)
on December 28, 2026 UTC. See the [installation instructions](../README.md#install).
The enforced local benchmark analyzed 100,000 lines in 9.459 seconds on Windows
with CPython 3.12.14, meeting the under-30-second target. The implementation
revision (`e04c1fa`) passed quality checks and all 12 OS/Python test jobs in both
[push CI](https://github.com/HHP8/RepoInsight/actions/runs/50911552417) and
[pull request CI](https://github.com/HHP8/RepoInsight/actions/runs/50916390183).
Main CI and the tagged build passed. The [PyPI publication run](https://github.com/HHP8/RepoInsight/actions/runs/52193415178)
published a wheel and source distribution that match the GitHub Release assets
byte for byte. See the [release checklist](release.md).
