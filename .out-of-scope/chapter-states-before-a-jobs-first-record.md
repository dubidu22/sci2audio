# Saying what a job will make before it has written its chapter record

The chapters API says "not generated" for the chapters a just-started audio job is about to
make, until the job writes its first chapter record. It does not say "being generated" from
the moment the job starts.

## Why this is out of scope

What a running job will make is read from its chapter record: the chapters the record plans,
less those the job reports made or taken so far (#1295, `docs/decisions/2026-12-03-1295.md`).
It is not read from the chapters the person asked for, because a job also takes chapters it
was not asked for. Before the first record there is nothing to read the plan from.

Saying it earlier would need the audio job to report its plan, or to write its chapter record,
at its start: a change to the job and to what it tells the job board, for a state no page
draws. Prepare and Listen show no chapter state at that moment, so no person sees "not
generated" there; only a reader of the API does, for the seconds until the first record.

Open this again if a page ever needs the state in that window.

## Prior requests

- #1664: "web: the chapters API says not-generated for chapters a just-started job is about to make"
