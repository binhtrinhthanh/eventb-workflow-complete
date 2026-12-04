# Schedule-diversity supplement

The runnable baseline uses the paper's workflow repository at
`52a229fb53e661bcc6720c71f6f14baa847133d5` and its Python/SQLite replay.
No inputs or outputs in that repository are modified.

Run the following commands sequentially for comparable generation timings.

    python restart_dfs.py /path/to/eventb-workflow-schedule-testing dfs-output
    python paired.py dfs-output
    python time_dfs.py /path/to/eventb-workflow-schedule-testing dfs-output/dfs_matched_timing.csv
    python priority_replay/diagnostics.py /path/to/eventb-workflow-schedule-testing pct-output --phase baseline

The DFS experiment replays the original sleep-set DFS, its first-leaf restart
variant, and both primary schedulers. All four use the same 3 configurations,
50 seeds, 16-replay cap, fault eligibility rules and paired checking procedure.
Sequence equality at replay 1 is checked between the two DFS procedures.
The three original schedulers' first-detection indices are compared against
the repository's archived ablation for every qualified paired trial. The per-suite timing in `suites.csv` is diagnostic. The matched DFS
timing in `dfs_matched_timing.csv` uses a prebuilt graph for both
methods and three repetitions per seed, alternating the order by seed
and repetition. Reported medians use all 150 measurements per method
and configuration.

`requests=0,capacity=0` denotes pooled counts in the derived counts CSV.
A blank first-detection index means the checker found no violation within the
available replays. Application-order diversity drops validation hooks before
counting distinct orderings. Timing is descriptive and machine-specific.

The archived PCT-inspired baseline is an empirical hook-level comparison.
The artifact does not establish a PCT probability bound for the adapter.

For manuscript integration, insert `Section_V_DFS_Restarts.tex` after
the sleep-set DFS paragraph and replace the request-priority prose with
`Section_V_PCT_Scope.tex`, retaining the existing request-priority table.
Use `Response_R3_R6.tex` for the corresponding author response and actions.
The added table has a new label, so subsequently numbered tables can
shift when the complete manuscript is compiled.
