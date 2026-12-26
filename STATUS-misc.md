# Misc time fix (2026-11-05)

Matt: 2.31h/day of "Internal / Misc" in Kimai is useless. Evens Chrome windows, Evens Slack, news, Beeper, Monarch, liftlog, Claude sessions all land there.

Branch `classify-by-title`. Backup of mappings: `project_mappings.json.bak-20261105-misc`.

- [x] title-split keys in common.py + tracker send path
- [x] matcher prompt: Life projects allowed, hints from config `classifier_hints`
- [x] mapping data: Misc mappings replaced, Android per-app mappings
- [x] measure (Nov 4: 3.76h -> ~0.7h) Misc before/after on last 7 days of logs
- [x] Matt approved refile
- [x] code review, PR #6 merged, tracker restarted 18:53

## Round 2 (Matt, 2026-11-05 evening)
Asked: refile Nov 2-4 yes; discord -> Newspeak; lifelog -> Life (Actuals, id 2); personal Chrome window by tab; Gmail by account; Granola -> Evens or CTFG; fix wrong titles; make it better.
- [x] capture active tab title (tracker.py CHROME script)
- [x] split shared Google domains per title; profile fallback (new Kimai project CTFG general bucket)
- [x] Granola by nearest work time
- [x] data fixes
- [x] refile Nov 2-4 done 19:10, snapshots refile-misc-snapshot-*.json; PR #7 merged, tracker restarted
