# Synthetic comparison project

The programs in this directory are deliberately synthetic static-analysis test inputs. Do not execute them on hardware.

- `baselines/swapped_baseline.json` is the historical 0.2.1 report, retained byte-for-byte. Its original input was not archived here; it is not relabeled as a current report.
- `programs/swapped_baseline_synthetic.nc` is a new synthetic counterpart created from the checked-in candidate fixture to demonstrate an equal-count, different-finding comparison. It is not a recovered historical input.
- `baselines/rc1/swapped_baseline.json` is freshly generated from that synthetic source, using the exact 0.3.0rc1 checker and project profile.

The versioned current baseline can be reproduced without editing historical evidence:

```sh
cncgate check examples/v04-trial-project/programs/swapped_baseline_synthetic.nc --config examples/v04-trial-project/.cncgate.toml --require-profile --format json --report-version 2 --out build/rebuilt-baseline.json
```

That command intentionally exits 1 with one configured software finding. Compare the resulting report with the supplied rc1 fixture. If the checker source/profile changes, regenerate both sides rather than editing provenance or fingerprints in archived JSON.
