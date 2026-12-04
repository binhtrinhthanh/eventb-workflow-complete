# Formal Verification and Schedule-Based Testing of Multi-Agent Workflows

This repository packages the code, experimental inputs, recorded results, and proof artifacts for the IEEE Access manuscript.

| Directory | Contents |
| --- | --- |
| [base-study](base-study/) | Event-B models, SQLite implementation, scheduling and replay scripts, analysis code, original results and proof artifacts |
| [supplements/pct](supplements/pct/) | Hook-level PCT baseline, exact depth-two control, and worker-thread cross-check |
| [supplements/dfs-restart](supplements/dfs-restart/) | Sleep-set DFS restart experiment, first-detection indices, and timing |
| [supplements/cpython-23812](supplements/cpython-23812/) | Historical CPython defect, before/after replay traces, and build instructions |
| [supplements/hook-refinement](supplements/hook-refinement/) | Event-B refinement sources, Rodin obligation inventories and logs, and supplementary checks |
| [supplements/evaluation](supplements/evaluation/) | Paired statistics, coverage, diagnostic traces, on-demand timing, and scaling results |

## Reproduction

The base study was evaluated at commit `52a229fb53e661bcc6720c71f6f14baa847133d5`
in [the original repository](https://github.com/binhtt/eventb-workflow-schedule-testing).
The `base-study/` directory is a source snapshot of that revision.

Run the base study with Python 3.12 and SQLite:

```sh
cd base-study
make test
make full
make supplemental
```

For PCT and DFS runs that record the original revision in their output,
use a separate checkout of the pinned repository and pass its path to
the scripts described in each supplement's README:

```sh
git clone https://github.com/binhtt/eventb-workflow-schedule-testing.git workflow-base-pinned
git -C workflow-base-pinned checkout --detach 52a229fb53e661bcc6720c71f6f14baa847133d5
```

The recorded timings describe the original measurement environments.
See the hook refinement README for the separate native Rodin procedure.
