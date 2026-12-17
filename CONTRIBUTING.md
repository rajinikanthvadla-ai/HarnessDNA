# Contributing to HarnessDNA

Maintainer: Rajinikanth Vadla.

1. Open an issue with a reproducible use case or defect.
2. Fork the repository and use a focused branch.
3. Add tests using temporary directories, not your actual agent home.
4. Run `python -m unittest discover -s tests -v`.
5. Document adapter behavior, client versions and limitations.
6. Open a pull request describing changes, test results and security impacts.

Never include personal agent logs, API credentials or private repository code.
Adapters must fail closed, preserve user-owned files, support previews, and
avoid modifying global settings unless a future design explicitly supports it.
