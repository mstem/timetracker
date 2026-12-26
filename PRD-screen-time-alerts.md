# PRD: screen time alerts and digital detox mode

Status: draft, waiting for Matt's sign-off. Written 2026-12-23. Five open questions are at the end, each with a recommendation.

## The request

From Matt's Todoist task: "Set up total screen time alerts based on phone plus computer, as well as phone on its own. Afterwards set up digital detox mode that rewards and encourages me for spending less time on screens than the day before. The intervention needs to be an actionable point in the day (i.e., not the very end of the day). It should be aware of my trips, schedules, and time zone changes."

## Problem and why now

The tracker records both screens, but Matt can't act on either during the day. Computer time goes to a local log as it happens and to Kimai at midnight. The tracker fetches phone time from RescueTime only after the day ends.

Daily averages for the 28 days from 25 November to 22 December 2026, derived from `logs/` and `logs/android/`:

| | Computer | Phone | Total, overlap removed |
|---|---|---|---|
| All 28 days | 210 min | 330 min | 499 min |
| At home, 1 to 14 December | 275 min | 299 min | 522 min |
| On the Asia trip, 17 to 22 December | 185 min | 426 min | 566 min |

The phone is the larger share, and it rose by about two hours a day on the current trip. Social networking apps average 74 minutes a day and messaging apps 54, by RescueTime category.

These totals cover this Mac and the phone. They leave out the MacBook Air, the office Mac Studio, Firefox on the Mac, TV, and any computer time while a manual Kimai timer is running, because the tracker discards it.

## Success criteria

Alerts (phase 1):

- One phone alert and one total alert at most per local day, each naming the limit, the current figure and the time of the newest phone data.
- Target: the phone alert arrives within 60 minutes of the crossing when the Mac has a network connection. The first build step tests whether RescueTime is fresh enough for this.
- The total never counts the same minute twice when both screens are in use.
- A replay of the 28 days above produces the same alerts as a hand check of the logs.
- Changing the Mac's time zone never sends a duplicate alert or carries yesterday's minutes into today.

Detox mode (phase 2):

- The check-in arrives in the early afternoon, local time, outside meetings, with a comparison to the same hour the day before.
- Target: average phone time over the first 28 days falls below the baseline. Compare home days with 299 minutes and trip days with 426, never one against the other.

## What exists and what is missing

| Need | What the code does today | Gap |
|---|---|---|
| Computer time | `tracker.py` polls every 2 seconds, stops counting after 10 idle minutes (2 hours for video), and writes UTC spans to `logs/<date>.json` | A span reaches the log only when the window changes, so a live total must add the session in progress |
| Phone time | `android_sync.py` gets app names and minutes from RescueTime in five-minute blocks | It runs once, 45 minutes or more after midnight |
| Overlap | `subtract_intervals` trims phone spans that overlap computer spans | Wrong while traveling, see below |
| Alerts | `notify_telegram.sh` sends the watchdog messages | It throws away Telegram's reply, so a rejected message looks sent |
| Meetings | `calendar_sync.qualifying_meetings` lists calendar events with outside guests | It reads whole Lisbon days and skips events without guests |
| Trips | `~/.claude/data/trips.json`, refreshed daily, has each stop's dates and trip type | It has no time zones |

Phone freshness decides whether a midday alert can work. RescueTime's developer page says the free plan syncs every 30 minutes, and data is available to the API as soon as it syncs. Its help pages add that Android can delay background syncs. The local files can't show the real daytime delay, because every fetch happened after midnight.

The Mac wakes often enough to send alerts while closed. In the logs its longest daytime gap was usually 18 minutes or less, including 26 and 27 November, when Matt didn't use it. It did lose its network connection for stretches on 16 and 17 December, a travel period.

### Phone timestamps are wrong on the current trip

`config.json` tells the tracker to read RescueTime's times as Lisbon time. Since 17 December, RescueTime's times have matched Bangkok. Every phone file from 17 to 22 December has entries stamped later than the moment the tracker saved the file. For example, the file for 22 December was saved at 18:45 UTC and ends at 23:59 UTC.

Daily phone totals are unaffected. The clock positions are seven hours off, which breaks the overlap trimming and places those phone entries at the wrong hours in Kimai. Fixing this for new data is part of phase 1. The trip averages above already correct for it.

## Scope

### Phase 1: alerts

- During the day, fetch today's phone time every 30 minutes and combine it with today's computer time.
- Send a Telegram message when phone time passes its limit, and another when total time passes its limit.
- Read phone times in the zone the phone is in.
- Keep the limits in `config.json`, with a switch to turn the alerts off.

Example: "Phone: 4h02 today, limit 4h. Phone data up to 15:55. Most used: Instagram, 48 min."

### Phase 2: detox mode

- **Afternoon check-in at 14:00 local time.** It compares today so far with yesterday at the same hour and names the app with the most time. Example when ahead: "Phone 1h40 by 14:00, 45 min less than yesterday at this time. Keep Instagram closed until dinner and today is a win." Example when behind: "Phone 2h50 by 14:00, 25 min more than yesterday at this time. An hour off it this afternoon puts you back in front."
- **Morning result at 09:00 local time.** It says whether yesterday was a win, gives the streak, and names any reward earned. The day's total isn't final until after midnight.
- **On and off switch** in `config.json`.

The 14:00 time comes from the 28-day replay. Being ahead or behind yesterday on phone time at 14:00 matched the day's final result on 23 of 27 days, and half of the day's phone time was still to come. At noon it matched on 22 days, and at 16:00 on 25 with 42% remaining.

### Out of scope

- Blocking or locking apps, on either device.
- Tracking the MacBook Air, the Mac Studio, Firefox, a tablet or TV.
- Buttons or replies in Telegram.
- A dashboard, charts or weekly report.
- Correcting phone entries already in Kimai.
- Adjusting targets for jet lag or sleep.

## How trips, schedules and time zones work

- **Day boundaries** follow the Mac's current zone, as the computer log already does. The Mac is on Bangkok time today.
- **Travel days.** On a day when the zone changes, or a trip stop begins or ends in `trips.json`, detox mode sends no comparison. The streak neither grows nor breaks. The next day compares with the last full day before travel. The limits in phase 1 still apply.
- **On a trip**, each day compares with the day before, which after the first full day is another trip day. The check-in leaves out maps and travel apps, since Matt needs them to get around. The phase 1 limits count them.
- **Meetings.** If a calendar event with other guests is under way, the message waits until it ends. An event Matt blocked out for himself doesn't delay it.
- **Quiet hours.** Nothing goes out before 09:00 or after 21:00 local time. An alert held past 21:00 is dropped.

## Constraints and edge cases

- **Partial phone data must stay out of `logs/android/`.** If the overnight fetch fails, the tracker reads whatever is stored for that day, sends it to Kimai and marks the day done. A half-day file there would lose the rest of the day. Today's running phone data needs its own file.
- **Old data and no phone use look alike.** RescueTime returns only blocks with activity. Every message therefore states how recent the phone data is.
- **Missing phone data is not a win.** If the overnight fetch has no phone data for a day, that day has no result, and the streak holds.
- **RescueTime's zone behavior is inferred.** The files show it, but no RescueTime page found describes it. The code must check that no phone block falls in the future, and log an error and skip the total alert if one does.
- **Capture must not pause.** The tracker loop runs every 2 seconds, so the phone fetch has to run outside it.
- **Computer time is classified at midnight.** A new app or site has no project until then, so its time counts as work during the day.
- **Restarts.** The tracker saves which alerts it has sent, and records one as sent only after Telegram confirms it.
- **Privacy.** Messages go through Telegram and name apps. They never include window titles or web addresses.

## Build plan

Phase 1, alerts:

1. Fetch today's phone data at several points in one ordinary day and compare it with the RescueTime app. This measures the real delay. If it is regularly over 60 minutes, stop and go to question 5.
2. Fix the phone time zone for new data, with tests for Lisbon, Bangkok and a day that changes zone.
3. Add `screen_time.py`: today's phone, computer and total minutes, with a dry run that prints them. Check it against the 28-day replay.
4. Make the Telegram script report failures, then add the two alerts, the saved state and quiet hours.
5. Run it live and tune the limits with Matt. Phase 2 starts after he says the alerts are right.

Phase 2, detox mode:

1. Add the same-hour comparison and the win rule, and replay them over the stored days.
2. Add the travel day and meeting rules, tested against the current trip in `trips.json`.
3. Add the 14:00 check-in, the 09:00 result, the streak and the rewards.

### What to reuse

- **timetracker** has the data, the overlap logic, the calendar connection and the Telegram channel. Everything above is an addition to it, with no new service.
- **lifelog**, Matt's own Android app, already reads screen time on the phone in the phone's zone and can post notifications. It sends the figure to its server about every four hours, which is too slow for alerts as it stands. It is the fallback in question 5.
- **time-wizard** is a website, **timewaste-footprint** analyzes YouTube channels, and **ntfy-triage** researches failure alerts. None of them measures screen time.

## Open questions

### 1. Does work time on the computer count?

Matt's job is on a computer, so a target that includes work punishes busy weekdays. Computer time filed under Life projects averaged 33 minutes a day over the 28 days, out of 210.

- **Count everything, everywhere.** Matches the request most literally. A busy workday after a quiet day off is likely to be a loss.
- **Alerts count everything; detox mode counts the phone plus computer time filed under Life.** Wins depend on time Matt can choose to cut. Work-related phone apps still count, and personal computer time in a new app is missed until midnight.
- **Leave work out of both.** The total alert would no longer be a total.

Recommendation: the second.

### 2. What are the limits?

The replay shows how often each limit would have fired in 28 days, and when:

| Limit | Days fired | Median time | Fired before 20:00 |
|---|---|---|---|
| Phone, 3 hours | 28 | 16:30 | 23 |
| Phone, 4 hours | 21 | 16:24 | 13 |
| Phone, 5 hours | 13 | 17:48 | 10 |
| Total, 7 hours | 22 | 19:12 | 14 |
| Total, 8 hours | 20 | 21:24 | 8 |
| Total, 9 hours | 12 | 22:24 | 2 |

A lower limit fires on more days and leaves more of the day to change course. A higher limit is rarer and often lands after quiet hours begin.

Recommendation: phone 4 hours and total 7 hours. Raise either one if the messages become easy to ignore.

### 3. What is the reward?

- **Encouragement and a streak only.** Needs nothing from Matt, and may wear thin.
- **A streak plus treats Matt chooses.** He writes a short list, and the morning message names the next one after every three wins. Any cost is whatever he puts on the list.
- **Money moved to a fun budget for each win.** Stronger, and it needs a connection to his finances.

Recommendation: the second. Until Matt writes the list, it works as the first.

### 4. Is beating the day before always the test?

Phone time was lower than the day before on 13 of 27 days. Beating it every day pushes the target toward zero, and a very good day makes the next one hard to win.

- **Always beat the day before.** Exactly as requested. Long streaks become unlikely.
- **Beat the day before, or stay under a floor.** A day under the floor is a win whatever happened yesterday. At 3 hours of phone time the floor would not have been met on any of the 28 days (the lowest was 3h10), so it stays a stretch.
- **Beat the seven-day average.** Steadier, and a different rule from the one requested.

Recommendation: the second, with a floor of 3 hours of phone and Life computer time combined.

### 5. If RescueTime is too slow, where does phone time come from?

This matters only if build step 1 finds delays regularly over 60 minutes.

- **Pay for RescueTime.** Its developer page says paid plans sync every 3 minutes. It adds a subscription, whose price needs checking then, and little code.
- **Use lifelog.** The phone would check its own total and could alert with no Mac or network. It splits the feature across two projects and needs a new app build on the phone.
- **Accept late alerts.** No extra work, and the 14:00 check-in would use older figures.

Recommendation: start on the free plan. If it is too slow, use lifelog, because it also covers days when the Mac is off or offline.
