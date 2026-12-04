# Native proof of the Execute/Transfer hook refinement

Rodin 3.9.0.202406100806-9b87fe13d and Java 21.0.13.1 were used with the
Atelier B 2.4.1.r16756 update-site release (core 1.7.1.r16756 and
Linux fragment 2.4.0.r16756). The tactic profile was Workflow Atelier
from workflow artifact commit 52a229fb53e661bcc6720c71f6f14baa847133d5.

- SharedWorkflowHooks_Rodin_Source.zip contains only the model sources.
- SharedWorkflowHooks_Rodin39_Proved.zip contains proof obligations,
  proof trees, proof statuses and static-check artifacts from a clean replay.
- clean_native_replay.log is the clean confirmation run log.
- native_inventory.json records the obligation names and statuses, and
  confirms agreement between the two clean runs.
- results.json contains the prior symbolic, finite, and SQLite checks rerun
  against the final source.

The lifecycle variant is a finite set of tagged hook steps. A fresh call
contributes its validation and application tags, a pending call contributes
its application tag, and a finished call contributes no tags. Validation
removes the validation tag; application removes the application tag.
The cardinality equals the earlier numeric measure, while Rodin can prove
convergence using proper set inclusion. The initial numeric-variant diagnostic
had three outstanding VAR obligations. The replacement preserves all
guards and assignments of the hook events.

## Re-run from source

Build Rodin 3.9 or install it from:
https://sourceforge.net/projects/rodin-b-sharp/files/Core_Rodin_Platform/3.9/

Install the Atelier B Provers release from:
https://www.atelierb.eu/update_site/atelierb_provers

Copy SharedWorkflowHooks_Rodin_Source.zip into a disposable models directory.
The launcher rewrites the copied archive to include generated results.

    RODIN_BUILD_TIMEOUT=160s bash /path/to/workflow-repo/proof/rodin-atelier.sh \
      --mode autoprove --strict --purge-proofs \
      --tactic-profile 'Workflow Atelier' /path/to/rodin /path/to/models \
      SharedWorkflowHooks_Rodin_Source.zip

To rerun the non-Rodin checks, install z3-solver 5.4.1.0 and run:

    python build_project.py /path/to/workflow-repo /path/to/output
    python check_refinement.py /path/to/workflow-repo \
      /path/to/output/SharedWorkflowHooks --output results.json

The native proof is for the execution-hook refinement of the Event-B
model. The finite checks and the directed SQLite witness provide independent
execution evidence at observed hook boundaries.
