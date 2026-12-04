# Supplementary evaluation diagnostics

Run against artifact commit 52a229fb53e661bcc6720c71f6f14baa847133d5.
The supplement leaves the benchmark source and frozen scheduling plan intact.

From the manuscript repository, use Python 3.12 and SQLite 3.53.1:

- Reproduce the original Python study: python code/reproduce.py --mode full
- Reproduce the paired ablation: make supplemental
- Run the diagnostics: python /path/to/diagnostics.py . --output /path/to/diagnostic-output --ablation outputs/supplemental/ablation.json
- Draw the updated detection figure with Matplotlib: python /path/to/plot_detection.py /path/to/diagnostic-output/bootstrap_curves.csv first_detection_bootstrap.pdf

Run performance measurements serially. The diagnostic's default IQR input is
the archived standalone timing dataset to preserve the measurement of record.
Pass --timing with a fresh timing CSV to analyse another run. The new batch
versus on-demand times are measured on matched trials on the rerun host.

The directed epoch-one trace and the duplicate-effect scenario stand apart
from the frozen benchmark. The request-priority diagnostic adapts the
priority-change mechanism of depth-two PCT to enabled hooks. The original
thread-based probability bound is outside the scope of this diagnostic.
The inheritance of native proof statuses is checked by the Python artifact
audit. Native Rodin re-proving is a separate procedure.

Coverage CSV fields give union counts across 50 seeds and the median number
of guard-invalidating pairs per suite. A guard invalidation requires both
validation hooks before the first application, an accepted first application,
and a true-to-false change of the later operation's model guard.

The duplicate-effect variant is deliberately constructed for the audit-only
diagnostic. It is not an independently authored benchmark fault.
