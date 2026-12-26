# Evens misfiling fix (started 2026-11-09)

PRD: `PRD-evens-misfiling.md`. Branch `evens-misfiling` (from origin/main 84bd09c), PR #8.

Matt's answers: fallback for hub and daily-briefing stays Evens; split hub, daily-briefing and ~/projects; refile the hub/daily-briefing timesheets plus CTFG-titled time on other Evens projects; add the bare "civictech.guide" Chrome profile suffix.

- [x] Backups: `project_mappings.json.bak-20261109-evens` (repo, gitignored), `~/Documents/timetracker-backups/config.json.bak-20261109-evens` (holds keys, kept out of the repo)
- [x] config.json: split keys, `ctfg_title_rule` {63, 76}, profile suffix, classifier hints
- [x] common.py CTFG rule, ai_matcher hook, 66/66 self-test
- [x] `refile_evens.py`, plan run: 31 timesheets, 4.09h leave Evens (CTFG 2.10, Life 0.52, No client/Work 1.47), 0.56h move inside Evens
- [x] Pinned "hub | launch season" and "daily-briefing | weekly newsletter text with daniel" to CTFG / Newsletter (38/37), from the 5 Nov transcript
- [x] code review: 6 fixed (72/72), Daniel/field guide breadth asked, long-title truncation left as known gap
- [x] Matt's yes (2026-11-10, Daniel breadth left literal, option A). Applied: snapshot `refile-evens-snapshot-20261110-152516.json` (gitignored), 31 deleted, 93 posted. Read back: Evens -4.09h, CTFG +2.10, Life +0.52, No client +0.39, Work +1.08; every day total within 1 s
- [x] commit 013fc79, PR #8 (https://github.com/mstem/timetracker/pull/8), known-gap comment posted
- [x] PR #8 review 1 (013fc79): 10 findings. Fixed 5 in 1bdaeff (post-before-delete, 404-only paging, missing log skip, activity borrow, interactive activity) plus refile idempotence (`refile-evens-posted.json`, 93 ids from the 15:25 run). Not real: Granola context keys (0 such sends in range), description shape (refile used the same raw top title describe_group does). Left: Daniel breadth (Matt kept literal; --link cannot override it), per-title model calls, per-sheet classify (one-off script)
- [x] review 2 at 1bdaeff: 9 findings. Fixed 3 in ba17a1b (specific CTFG folder/profile mapping beats the generic rule; failed delete takes pieces back; pieces sum exactly). Rest: Daniel breadth (Matt), Granola context keys (none in range), meeting-clip proportions (PRD edge case), model calls, billable/exported reset (none exported)
- [x] review 3 at ba17a1b: 10 findings, 7 repeats or refactors. Fixed 3 in 30a3ce8 (slivers fold into largest piece, timed-out delete checked with a GET, clear error for a bad --evens-project)
- [x] review 4 at 30a3ce8: 10 findings. Fixed 3 in ee7af46 (exported sheets left alone, ambiguous matches on two projects skipped, timed-out post found and taken back). Judgment, for Matt: --keys refile re-resolves hub sheets and would overwrite a hand edit in Kimai
- [x] review 5 at ee7af46: 9 findings. Fixed 3 in f40f4dd (no-answer GET keeps pieces and stops, folder entries grouped by sent title keys, "So" in docstring)
- [x] review 6 at f40f4dd: 9 findings. Fixed 3 in 8cc9b34 (take_back failures recorded, nothing-moves check after folding, exported warning only for Evens)
- [x] review 7 (low) at 8cc9b34: no findings
- [ ] merge PR #8: the auto mode classifier denied the merge (Merge Without Review) on 2026-11-10 15:47; waiting on Matt
- [ ] then restart the launchd job com.terminaltracker with kickstart -k (daemon PID 46673 runs the old code)
- [ ] Matt: Mailchimp (chrome:us19.admin.mailchimp.com → Comms 11, an Evens project; 0.52h Oct-Nov) A refile+remap / B remap only / C leave (the running daemon still has the old code; config changes already live)
- [ ] Next (after PR #8 merges, coordinated with hub-08 on 2026-11-10): multi-title descriptions per Chrome Downloads/timetracker-descriptions-2026-11-10.txt, format "Title (25m); Other (1h5m)", fresh branch from origin/main, no backfill without Matt's yes, message hub-08 before merge

## Format contract for the queued multi-title descriptions (from hub-08 / daily-briefing-5a, 2026-11-10 16:04; parser in daily-briefing PR 61, unmerged)
- Segments are "Title (25m)", "(1h5m)" or "(1h)", joined by "; ". Every segment carries a tag, the last one included. Never put "; " inside a tag. Turn any "; " inside a title into ", ".
- The parser splits only at a "; " that directly follows a tag, so a single title that contains "; " still parses.
- Keep descriptions short. A cut-off last tag is tolerated if Kimai truncates.
- Old single-title descriptions keep working.
- The tags must add up to the timesheet's length: fold the time of dropped generic titles (new tab, "EVENS", sign-in pages) into one final segment, "other (7m)".

## 2026-11-10 afternoon
- [x] PR #8 merged (419965c) on Matt's "Merge 8". Tracker restarted at 16:13:33 on main, launchd PID 32742.
- [x] Mailchimp (Matt: "Mailchimp time is CTFG"): chrome:us19.admin.mailchimp.com remapped 11/10 → 38/37 (CTFG / Newsletter). Refiled #6948 (5 Nov, 6.5m) and #6987 (6 Nov, 15.6m). Evens -0.37h, CTFG +0.37h, day totals exact. Snapshot `refile-evens-snapshot-20261110-161533.json`. The earlier 0.52h figure overstated it: the 0.15h October part was a Todoist task named "mailchimp".
- [x] Decision 2b: hand-set mappings ("manual": true from --link, --map, interactive) beat the CTFG rule. PR #9, with the refile multi-line Sent fix.
- [x] PR #9 reviews: medium a266f76 (fixed 3), medium 4b35361 (fixed 3), low eca5866 no findings
- [x] PR #9 merged (192d2b4) on Matt's "Merge 9". Tracker restarted 16:27, PID 63531
- [x] Multi-title descriptions on branch multi-title-descriptions (2225635), 124/124 tests. Kimai 2.71.0 description is TEXT with no length check; cap 500. Dry run of 6 Nov: /private/tmp/claude-501/-Users-home-Projects-timetracker/14ed45ac-d30f-488e-ae9a-5f67494128c5/scratchpad/desc-2026-11-06.txt
- [x] Branch reviews: medium 2225635 (fixed 6), low 68a4d76 clean; security review flagged the narrowed secret filter, made fail-closed in 8dd7313 (137/137); low review at 8dd7313 clean; second security pass fixed in 9ca86b8 (PIN, password, token words, codes said outright), 143/143, low review at 9ca86b8 clean
- [x] Pushed on Matt's yes; PR #10 https://github.com/mstem/timetracker/pull/10. Today's dry run under the current split: hub sessions are single-title timesheets; multi-title only for unsplit folders. Examples sent to hub-08 for the daily-briefing parser
- [x] hub-08 parser check passed; PR #10 merged 16:47 (314beb4) on Matt's "Merge 10"; tracker restarted, PID 7740. Matt: A, keep project folders unsplit. No backfill of old descriptions

## Weekly Theme/editorial draft (hub-08 asked 16:42; read-only, waiting on Matt)
- Source: calendar_sync.py, a recurring Tuesday 16:00-16:30 event with the external guest daniel@civictech.guide. The model files it fresh each week from the title; nothing saves its answer or applies the CTFG rule to meetings.
- 15 in Kimai: #11 (2026-07-14) on Meetings 54, not Evens; 14 on Evens = 7.0h: #265 (07-28, general bucket 23) plus 13 on Comms 11 (#143 #357 #4038 #4247 #4517 #4641 #5041 #5416 #5783 #6020 #6368 #6677 #6782).
- Proposed: snapshot, then PATCH the 14 to CTFG / Newsletter 38/37. Plus a PR so calendar_sync applies the CTFG rule (title words or a civictech.guide guest) and saved "meeting:<title>" mappings. Today's occurrence syncs at tonight's send.
- Matt (via hub-08, 16:47): "Filter it out entirely." PR #11 (branch calendar-skip-titles): calendar_sync skips "Weekly Theme/editorial draft" and its small variants; reviews: medium (fixed to word-for-word match, logging, docs in 070630a), low at 070630a clean; 159/159. Needs Matt's "merge 11" and a restart before tonight's send.
- Cleanup proposal sent to hub-08: delete all 15 (7.5h), post the 160 min logged in those slots under current mappings (Evens gets 59.6m back, so it ends down about 6.0h). Detail: /private/tmp/claude-501/-Users-home-Projects-timetracker/14ed45ac-d30f-488e-ae9a-5f67494128c5/scratchpad/weekly-theme-cleanup.txt. Nothing written to Kimai.

## 2026-11-10 evening (Matt's 17:36 approvals)
- [x] PR #11 merged at 070630a (merge a4d2f4d). Tracker restarted 17:38:28 on main, launchd PID 86784
- [x] Weekly Theme cleanup applied: snapshot `weekly-theme-snapshot-20261110-174042.json` (gitignored), posted ids `weekly-theme-posted-20261110-174042.json` (untracked). Deleted all 15 (7.5h), posted 41 timesheets (187.3 min), every post read back, all 15 day totals changed by exactly the planned amount. Script: scratchpad weekly_theme_apply.py
- The proposal's "160 min" headline was an awk slip (it read the word "bucket:" as the 07-28 figure and dropped 27.1 min); the per-slot detail Matt approved totals 187.5 min and was applied as written
- Posted by project: Evens general bucket 59.9m, CTFG general bucket 28.5m (incl. the 11 Aug "Matt and Dan talk Strategy" Meet, 16m, moved from Coding per Matt), Tech dev 28.2m, Misc 23.9m, Coding 21.1m, digital citizenry 16.1m, Finances 3.4m, Theory of change app 2.1m, Web browser 1.8m, Messaging 1.1m, hitlist app 0.8m, European election data 0.3m, HEALTH 0.1m
- Open question for Matt: the 28 Jul slot's 27m is a meet.google.com tab on the Evens profile during the event, likely the call itself; it went to Evens general bucket as proposed
- [x] PR #12 (generic-only groups read "other (Nm)" for app, site and phone keys; terminal folders keep their name after the title filter; "~", "-zsh" and legacy "[chrome]" keys fall to "other"). Reviews: medium 984280c (fixed terminal folders), medium 254518f (fixed secret/noise folder keys), low 64e6031 clean; 167/167. Merged a376a67. Tracker restarted 17:46:24, PID 911
- Known, left: refile scripts match timesheets by description and minutes, so two generic groups with the same minutes on one day now share "other (Nm)"; on different projects refile_evens skips them with a warning, on the same project the swap is within a minute
