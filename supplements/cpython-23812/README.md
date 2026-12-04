# Historical queue defect

Source: https://bugs.python.org/issue23812

- Defective CPython revision: 40c0ce472e560ba9514300e800e4be020931a45f
- Fix revision: 22506d24ee1a82fc9e5d268645113d1256114072
- Workflow scheduler: commit 52a229fb53e661bcc6720c71f6f14baa847133d5

From an x86-64 Linux host with GCC, make, curl, and Python 3.12, run:

    bash reproduce.sh /absolute/path/to/workflow-repo /absolute/path/to/build-dir

The script builds both CPython 3.5.0b4+ revisions and runs all three legal
application orderings on each. The two schedulers generate 50 suites of 16
schedules each. The harness replays the resulting application orderings on
both revisions. The directed test order is used only as a control.
Synthetic probe hooks are no-ops in the queue adapter. The queue-specific
executable abstraction drives selection, and a FIFO conservation oracle
checks the historical implementation. The queue abstraction has no Rodin proof.

For modern GCC and glibc, the build uses warning compatibility flags and
renames the old private sinpi helper in Modules/mathmodule.c to avoid a
symbol clash. All original Lib/asyncio files were checked byte-for-byte
against their respective archives. No networking or TLS is used in the run.

results/summary.json contains detection counts and the three directed cases.
The two *_traces.json files contain all completed replays with observations.
results/source_verification.txt records the source checks. The regression
programme asserts the expected before/after distinction on every replay.
