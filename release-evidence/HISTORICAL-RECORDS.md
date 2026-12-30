# Historical raw execution evidence (reference only)

The previous candidate's historical QA/DX/MCP records are kept in the fixed Git history at commit `725e8831e29cb52796f165487e00446089553c2e`. They are intentionally **not copied into the current candidate source archive or distributions**: older process logs may include workstation-identifying paths and are not execution evidence for this candidate.

This index records the relative historical references and actual Git blob content digests for traceability; it does not re-attest the historical claims. It does not delete or rewrite the old public history, and it does not authorize redistributing the original raw logs. The immutable historical manifest records its original claimed hashes (18 of 20 matched in the baseline audit).

| Historical relative path | Original Git-blob bytes | Original SHA-256 |
|---|---:|---|
| `release-evidence/DX/install-smoke.md` | 10174 | `a015fa8d80f1102f3b737e1ff1dfab70dff5789777ec6825a7e6027e21f7a1a9` |
| `release-evidence/DX/performance.csv` | 1211 | `951f42afdf1731fc02974db12ff94fcd3e974dc419e6f824535b98f28dab0517` |
| `release-evidence/MCP/contract-checks.json` | 5688 | `944d2c4449bc569d265501b95a2fd3948ade4fc29c16fa9df22eb3582ac95284` |
| `release-evidence/MCP/tools-list.json` | 4654 | `98bc7ef3d9bb6d89a687547688c8813d76af129751900942487fca04f485c3d1` |
| `release-evidence/QA/execution-matrix.json` | 12736 | `6fff0e6051d70c6a8665d8dc76dfb77ddd6f9772497babe2bc2dd14b76d97f56` |
| `release-evidence/QA/goldens.csv` | 2972 | `1d852cbeda7600c7677320055efaa41263604af2d22f0e1e52a3102db3ca81f1` |

Use the separately generated external candidate evidence bundle and its SHA256SUMS for current results; do not infer them from this index.
