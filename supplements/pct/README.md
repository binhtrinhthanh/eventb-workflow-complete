# PCT baseline and exact depth-two control

Run from an environment with Python 3.12 and SQLite, against the
workflow repository at commit 52a229fb53e661bcc6720c71f6f14baa847133d5.

    python pct_baseline.py /path/to/workflow-repo new-results
    python threaded_check.py /path/to/workflow-repo new-results

The implementation follows the priority and change-point rules of
Burckhardt et al., ASPLOS 2010 (DOI 10.1145/1736020.1736040), with
the depth parameter set to two. An operation occurrence is one
two-step logical thread. Probe and apply are atomic, and the
adapter graph determines when each step is runnable. Hook execution
in the full comparison uses the same paired checker as the paper.
The cross-check dispatches the recorded schedules to actual Python
threads, forwarding one hook at a time and waiting for completion.

The exact depth claim is limited to the isolated two-thread stale
reservation control. The full fixture experiment reports empirical
results without assuming depths for its mutants. This code reimplements
the PCT scheduling algorithm; it does not use the original x86 tool.

- pct_counts.csv: counts by configuration, budget, and oracle.
  Configurations 0/0 denote pooled results.
- pct_trials.csv: first detecting replay for each qualified trial.
- pct_schedules.jsonl: priority permutations, demotion steps, and hook orders.
- depth2_control.json: exact PCT outcomes for the isolated control.
- threaded_crosscheck.json: first failing hook indices and test coverage.
- environment.json: software versions and run totals.

Replace the request-priority subsection and its table in Section V-E
with Section_V_PCT.tex. It preserves the original table label.
Align the benchmark description in Related Work with
Section_VI_PCT_Closing.tex. In the reviewer response, replace the PCT
part of R3 with Response_R3_PCT.tex and retain the DFS and R6 additions.
