# Coaching app, first version: design

Status: approved in conversation. Working name: **Touchline**.

## Intent
One app a volunteer can run a local team on and a Division I staff can use as its main tool, priced by level.
This version exists to get a head coach's detailed reaction. First sport: women's soccer. First reviewer: a
Division III head coach, so the app opens at the College level.

## Levels (prices are untested guesses)
| Level | Price | Modules |
|---|---|---|
| Local | Free | home, roster, schedule (attendance, availability) |
| Club / High school | $49/mo | + lineup and depth, practice plans, equipment |
| College | $299/mo | + recruiting, scouting, staff |
| Division I | $1,500/mo | + contact log across staff, roster and aid plan, travel |

Feedback and Plans are on every level.

## What Division III changes
- No athletic scholarships. The recruiting board follows admission instead: watching, contacted, visited,
  applied, admitted, committed. Each recruit carries an admissions read. No athletic-aid field shows at College.
- Aid and the roster cap belong to Division I. Women's soccer is capped at 28 at schools covered by the House
  settlement (ncaa.org, soccerwire.com).
- Season-day limits were not verified, so the app doesn't state any. Ask the coach.

## Behaviour
- The demo's "today" is pinned to Tuesday 13 October 2026, so matches, scouting, applications and gear are all live.
- Add, edit and delete everywhere; delete can be undone. Data stays in the browser. Reset restores the sample.
- A feedback button on every screen records the screen, kind and note. The list can be copied as text.

## Non-goals
Logins, sync, payments, messaging, video, compliance certification, other sports.
## Anti-goals
Real student or medical data. Any real school's name, marks or records.

## Approaches
1. **Static web app, no build step (picked).** Runs from a link on phone and laptop; quick to change after feedback.
2. Full stack with accounts now. Weeks of work resting on guesses the coach hasn't corrected.
3. Clickable mock-ups. Cheaper, but a coach can't judge a tool she can't put a lineup into.

## Boundary
Lives in `coach-app/` and shares no code with the GPL trivia game in this repository. Move it to its own
repository before selling it.
