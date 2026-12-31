# Source-backed tasks

Tasks are a specialised Action, distinct from claims about activity, evidence
review, and an ordinary note with a TODO heading. KNOT owns the task record and
its operational decisions. A client such as Workbench projects them; it does
not rewrite a source or maintain another task list.

## Create and inspect

Use the owner-local `knot task` commands. Preserve the original message,
notebook transcription, or manual commitment as a native note first. Identify
its exact immutable revision and quote/offset. Create a Task with a fresh UUID
in the entity namespace, and retain that ID if retrying the same operation.

```sh
knot --data-root /absolute/dataset task list
knot --data-root /absolute/dataset task create \
  --entity urn:knot:entity:11111111-2222-4333-8444-555555555555 \
  --title 'Prepare the demo' --why 'Explicit commitment' --kind commitment \
  --source-revision REVISION --quote 'I will prepare the demo.' \
  --character-offset 0 --agent 'Actual authoring agent'
```

Select existing related entity IDs using repeatable `--related-entity`.
They are author-declared associations, not accepted domain assertions. An
optional `--due YYYY-MM-DD` is a stated due date, never inferred.
For an uncertain follow-up choose `--kind review`; only the owner may accept
it. Do not convert every TODO in historical notes automatically.

The read result returns task identity, status, exact evidence, related entity IDs,
its source revision and an expected decision head. Use it before writing:

```sh
knot --data-root /absolute/dataset task decide TASK_ID complete \
  --revision TASK_REVISION --expected DECISION_HEAD
```

Use `none` for the initially absent decision head. Decisions include
focus/next/later, accept, complete, dismiss and reopen. A conflict requires
refreshing; no blind overwrite. The original note remains unchanged. An
explicitly completed task is not a verified knowledge assertion. Whole-dataset
MCP readers can use `knot_tasks`; owner authoring additionally exposes
`knot_task_create` and `knot_task_decide`. Scoped readers do not receive a global
task list. Tool availability is not authorisation to decide for the owner.

## Record how you finished

An owner editor can offer a short explanation when you complete a task, for
example “Sent the updated brief to the launch team”. The explanation and tick
share a single revision of **Work Agenda decisions**. The source and its
quotation are unchanged. Leaving the explanation out preserves the original
checklist format. Reopening clears the current explanation and keeps it in
the earlier revision.

Saving stays local. [Dataset synchronisation](datasets.md#git-refresh-and-push)
is a separate owner action and may publish other notes and commits. See the
[owner API](reference/python-api.md#owner-local-tasks-and-synchronisation)
for capability checks and limits.

## Compatibility

The versioned `knot.tasks/1` owner-local contract uses native curated task
notes and the existing Work Agenda decision note with immutable revisions.
Legacy `workbench-action/1` records retain their existing IDs, priorities and
decisions. An ordinary Org TODO is not automatically a task; explicitly create
one with source evidence. A task is stored using the existing Action declaration
and a separate versioned record with explicit Task qualification; new readers project it as a Task subtype.
This preserves native-file compatibility for older KNOT readers. Older Agenda
clients cannot manage new tasks, and after a new task decision they refuse unknown
checklist rows. Upgrade Workbench before ticking new tasks. Rehearse the new
publication and tick/reopen on a disposable copy. No data migration is necessary
to read legacy actions.

Upgrade KNOT on all machines before saving a completion explanation. An older
task reader refuses the extended checklist, protecting the new rows from an
accidental rewrite. The note history remains readable through the note API.
