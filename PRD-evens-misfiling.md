# PRD: stop filing CTFG and personal work under Evens

Status: draft, waiting for Matt's sign-off. Nothing in Kimai or the mappings has changed yet. Written 2026-11-09.

## Problem

Two terminal folders run Claude Code sessions for every area of Matt's work, and each maps whole to Evens / Evens general bucket (project 23, activity 22):

- `~/projects/hub`: the model mapped it to Evens on 2026-09-26 at 02:16, first applied to the 25 Sep send (`ai_matcher.log`, "Auto-classified 9 activity key(s)").
- `~/projects/daily-briefing`: mapped to Evens since at least April. This key, not the hub, produced "✳ Weekly newsletter text with Daniel" (5 Nov, 6.8 min, `tracker.log` line "Sent [2026-11-05] ... (~/projects/daily-briefing)").

The tracker sends one Kimai timesheet per key per day, described by its longest title, so "✳ launch season, 116.5 min" on 5 Nov is the whole hub day. The Evens weekly summary (`~/Projects/daily-briefing/evens-weekly-summary.py:255`) reads every Evens-customer timesheet into its "Time logged" table and its prose, so these entries reached every weekly report since 25 Sep.

Splitting a key alone does not fix it. `resolve_mapping` (`common.py:481`) sends a title the model left unmapped back to its base key's project, which for the hub is Evens.

## Damage, 25 Sep to 8 Nov

44 Kimai timesheets on Evens general bucket, 7.75h: hub 5.89h, daily-briefing 1.86h. None has Kimai's `exported` flag set. Minutes per category come from splitting each Kimai timesheet across the titles in that day's local log (`logs/<date>.json`); categories are my reading of titles plus five session transcripts.

| Week of | Evens | CTFG | Personal | Own tooling | Cross-project sprint | Unclear | Total |
|---|---|---|---|---|---|---|---|
| 21 Sep | 0.00 | 0.00 | 0.54 | 0.33 | 0.61 | 0.12 | 1.61 |
| 28 Sep | 0.03 | 0.00 | 0.09 | 0.35 | 0.07 | 0.62 | 1.15 |
| 5 Oct | 0.04 | 0.00 | 0.00 | 0.00 | 0.00 | 0.00 | 0.04 |
| 12 Oct | 0.08 | 0.00 | 0.03 | 0.00 | 0.47 | 0.11 | 0.70 |
| 19 Oct | 0.26 | 0.00 | 0.01 | 0.26 | 0.37 | 0.10 | 1.00 |
| 26 Oct | 0.00 | 0.03 | 0.00 | 0.01 | 0.00 | 0.01 | 0.05 |
| 2 Nov | 0.18 | 0.99 | 0.03 | 0.70 | 1.27 | 0.04 | 3.20 |
| Total | 0.59 | 1.02 | 0.70 | 1.64 | 2.79 | 1.01 | 7.75 |

Per Kimai project: all 7.75h sit on Evens general bucket (23). No other Evens project received hub or daily-briefing time.

Largest titles: launch season 52m CTFG (5 Nov session was the CTFG newsletter, testimonials and the Craig Newmark ask, plus a few Evens and personal email drafts); vamos 96m and lightning round 41m cross-project; project triage after wi-fi twins 23m and launch checklist 19m own tooling; garden irrigation 21m and dryer vent 7m personal; "prd for number 2" 25m in daily-briefing unclear. The full title list is in the session scratchpad output and will be reprinted in the refile plan.

The CTFG-name rule also catches about 70 min of other Evens-filed time outside these two keys, mostly CTFG-profile Chrome windows on `localhost:4310` (33 min, filed to Evens meetings because the title ends "- civictech.guide" without the parentheses `profile_projects` looks for) and `exploreforest.ai` windows named "ctfg" (15 min, Evens digital citizenry).

## Success criteria

- A hub session titled "Weekly newsletter text with Daniel" files to a CTFG project; a hub session titled "Evens weekly summary Google Doc" files to Evens. Both pinned by tests in `tracker.py --self-test`.
- No title naming Daniel, CTFG, Civic Tech Field Guide, Field Guide, Superbloom or Simply Secure resolves to an Evens project, whatever key it came from and whatever the model or an existing mapping says.
- After the refile, Evens general bucket holds none of the CTFG, personal or own-tooling minutes listed above, every deleted timesheet sits in a snapshot file, and the day totals in Kimai match the totals before.

## Scope

In:
1. Add `~/projects/hub` and `~/projects/daily-briefing` to `title_split_keys`.
2. CTFG hard rule in `common.py`: any Mac entry whose title matches the pattern gets its own title key, whatever its base key; `resolve_mapping` overrules any Evens answer for such a key with CTFG general bucket (63, activity 76), and keeps a CTFG project the model chose (Newsletter, 38, for the Daniel newsletter title). `ai_matcher` gets the same check so it never saves an Evens mapping for such a title.
3. Refile script, modeled on `refile_misc.py`: per day, snapshot the listed Evens general bucket timesheets to `refile-evens-snapshot-<date>.json`, delete them, post the same entries again per title under the new rules. Dry run first, printing every title with its target project, for Matt's approval.
4. Tests for both behaviors, code review, PR.

Out: the Evens weekly summaries already written (they get regenerated only if Matt asks), the `profile_projects` suffix gap on `localhost:4310` (reported here, fixed only if Matt asks), any change to Kimai projects.

## Decisions for Matt

See the chat reply; each one is reprinted there with options and a recommendation.

## Build plan

1. Branch from `origin/main`. Back up `project_mappings.json` to `project_mappings.json.bak-20261109-evens`.
2. Failing tests first, then the CTFG rule and split keys.
3. Dry-run refile, show plan, wait for Matt's yes.
4. Snapshot, refile, read Kimai back and compare totals.
5. Code review, PR, restart the tracker.

## Edge cases

- Titles naming both organizations ("ctfg mcp evens prize call blurb") and Evens work that cites CTFG ("civic tech field guide taxonomies" in theory-of-change, 1.4 min) go to CTFG under the rule as written.
- "Daniel" matches any Daniel. Matt named it as a CTFG signal; no Evens Daniel appears in the scanned titles.
- Untitled hub entries (19 min) keep the base key and follow whatever the base mapping becomes.
- Meeting time was clipped out before each send, so Kimai minutes run slightly under log minutes; the refile re-clips the same way `refile_misc.py` does.
