// Invented sample program. No real person, school or record.
import { samples } from './library.js';

export function seed() {
  // num, name, position, year, foot, status, back, note, aid %
  const P = [
    [1, 'Maren Osei', 'GK', 'Sr', 'Right', 'Available', '', 'Organizes the back line. Wants reps on crosses.', 80],
    [2, 'Tessa Lindqvist', 'DEF', 'Jr', 'Right', 'Available', '', 'Overlaps early. Watch space behind her.', 40],
    [3, 'Inés Calloway', 'DEF', 'So', 'Left', 'Available', '', 'Best left foot on the team. Takes inswingers.', 50],
    [4, 'Bridget Afolabi', 'DEF', 'Sr', 'Right', 'Available', '', 'Captain. First header on every set piece.', 75],
    [5, 'Paige Romanelli', 'DEF', 'Jr', 'Right', 'Limited', '2026-10-15', 'Non-contact until Thursday.', 40],
    [6, 'Lucía Harkness', 'MID', 'Sr', 'Right', 'Available', '', 'Sits and screens. Loses shape when we chase.', 65],
    [7, 'Annika Boateng', 'FWD', 'Jr', 'Right', 'Available', '', 'Seven goals. Most from the back post.', 80],
    [8, 'Camille Dufresne', 'MID', 'So', 'Left', 'Available', '', 'Receives on the half turn. Shoot more.', 45],
    [9, 'Riley Vandermeer', 'FWD', 'Sr', 'Right', 'Available', '', 'Presses the first pass well.', 70],
    [10, 'Soraya Whitfield', 'MID', 'Jr', 'Right', 'Available', '', 'Set-piece taker, right side.', 85],
    [11, 'Hana Kowalczyk', 'FWD', 'Fr', 'Left', 'Available', '', 'Direct. Learning when to recycle.', 35],
    [12, 'Joelle Prentiss', 'DEF', 'Fr', 'Right', 'Available', '', '', 20],
    [13, 'Delaney Moss', 'DEF', 'So', 'Left', 'Out', '2026-10-27', 'With the trainer. Back late October.', 25],
    [14, 'Priya Raghunathan', 'MID', 'So', 'Right', 'Available', '', 'Earned minutes in the last two matches.', 30],
    [15, 'Emerson Tate', 'MID', 'Fr', 'Right', 'Available', '', '', 20],
    [16, 'Kaia Holloway', 'DEF', 'Jr', 'Right', 'Available', '', 'Can play either center back spot.', 30],
    [17, 'Noor Haddad', 'FWD', 'So', 'Right', 'Available', '', 'Impact sub. Changes the pace late.', 35],
    [18, 'Greta Sorensen', 'MID', 'Sr', 'Left', 'Available', '', '', 40],
    [19, 'Alina Petrakis', 'DEF', 'Fr', 'Left', 'Available', '', '', 15],
    [20, 'Wren Castellano', 'FWD', 'Fr', 'Right', 'Available', '', '', 25],
    [21, 'Molly Achterberg', 'MID', 'Jr', 'Right', 'Out', '2026-10-14', 'Class conflict on Tuesdays.', 20],
    [22, 'Zora Kimball', 'GK', 'So', 'Right', 'Available', '', 'Strong with her feet.', 30],
    [23, 'Farrah Lindgren', 'FWD', 'Jr', 'Left', 'Available', '', '', 25],
    [30, 'Eliza Nakamura', 'GK', 'Fr', 'Right', 'Available', '', '', 10],
  ];
  const players = P.map(([num, name, pos, year, foot, status, back, note, aid]) => ({ id: 'p' + num, num, name, pos, year, foot, status, back, note, aid }));

  const roll = odd => Object.fromEntries(players.map(p => [p.id, odd[p.num] || 'Present']));
  const E = [
    ['Match', 'at Cedar Mills', '2026-10-03', '13:00', '15:00', 'Cedar Mills', 'W 2\u20130', { 13: 'Excused' }],
    ['Practice', 'Recovery and film', '2026-10-05', '16:30', '17:45', 'North Field', '', { 13: 'Excused', 17: 'Late', 20: 'Absent' }],
    ['Practice', 'Breaking a low block', '2026-10-06', '16:30', '18:15', 'North Field', '', { 13: 'Excused', 21: 'Excused', 23: 'Late' }],
    ['Match', 'vs Port Ellery', '2026-10-07', '19:00', '21:00', 'Heron Stadium', 'D 1\u20131', { 13: 'Excused' }],
    ['Match', 'vs Saint Brannock', '2026-10-10', '14:00', '16:00', 'Heron Stadium', 'W 3\u20131', { 13: 'Excused' }],
    ['Practice', 'Recovery and video', '2026-10-12', '16:30', '17:45', 'North Field', '', { 13: 'Excused', 15: 'Absent', 5: 'Excused' }],
    ['Lift', 'In-season strength', '2026-10-13', '07:00', '07:50', 'Weight room'],
    ['Meeting', 'Captains check-in', '2026-10-13', '12:15', '12:45', 'Coaches\u2019 office'],
    ['Practice', 'Playing through a high press', '2026-10-13', '16:30', '18:15', 'North Field'],
    ['Practice', 'Set pieces and walk-through', '2026-10-14', '16:30', '17:30', 'Heron Stadium'],
    ['Match', 'at Wexcombe', '2026-10-15', '18:00', '20:00', 'Wexcombe, turf'],
    ['Meeting', 'Recruit visit day', '2026-10-17', '10:00', '14:00', 'Student center'],
    ['Practice', 'Finishing under pressure', '2026-10-19', '16:30', '18:00', 'North Field'],
    ['Match', 'vs Thornbury', '2026-10-21', '19:00', '21:00', 'Heron Stadium'],
    ['Match', 'at Lowell Point', '2026-10-24', '13:00', '15:00', 'Lowell Point'],
  ];
  const events = E.map(([type, title, date, start, end, place, result = '', odd], i) => ({ id: 'e' + i, type, title, date, start, end, place, result, ...(odd ? { att: roll(odd) } : {}) }));

  const G = [
    ['Home shirt', 'H-07', 'M', 'Good', 'p7', '2026-11-20'], ['Away shirt', 'A-10', 'S', 'Good', 'p10', '2026-11-20'],
    ['Rain jacket', 'RJ-14', 'L', 'Good', 'p4', '2026-10-09'], ['Rain jacket', 'RJ-15', 'M', 'Worn', 'p17', '2026-10-09'],
    ['GPS vest', 'GPS-03', 'M', 'Good', 'p6', '2026-10-12'], ['GPS vest', 'GPS-04', 'S', 'Repair', '', ''],
    ['GPS vest', 'GPS-05', 'M', 'Good', '', ''], ['Keeper gloves', 'KG-02', '9', 'Worn', 'p22', '2026-11-20'],
    ['Training bibs, yellow', 'TB-Y', 'Set of 12', 'Good', '', ''], ['Match balls', 'MB-1', 'Set of 10', 'Good', '', ''],
    ['Travel bag', 'BG-21', 'One size', 'Good', 'p11', '2026-11-20'], ['Winter coat', 'WC-08', 'M', 'Good', '', ''],
  ];
  const gear = G.map(([item, tag, size, cond, holder, due], i) => ({ id: 'g' + i, item, tag, size, cond, holder, due }));

  const plans = [
    { id: 'pl1', title: 'Playing through a high press', date: '2026-10-13', target: 105, focus: 'Wexcombe press with three. Find the free fullback early.', blocks: [
      { name: 'Activation and passing patterns', min: 15, note: 'Two touch, open body before receiving' },
      { name: '5v2 into 5v3', min: 15, note: 'Third player arrives on the coach\u2019s call' },
      { name: 'Build-out 8v6', min: 25, play: 'b-press', note: 'Start with the keeper. Goal is crossing halfway under control' },
      { name: 'Phase play down the left', min: 20, note: 'Inés high, Camille drops into the gap' },
      { name: '11v11, conditioned', min: 25, note: 'Red presses with three up' },
    ] },
    { id: 'pl2', title: 'Set pieces and walk-through', date: '2026-10-14', target: 60, focus: 'Light legs. Know every job.', blocks: [
      { name: 'Rondo', min: 10, play: 'b-rondo', note: 'Two touch' }, { name: 'Attacking corners', min: 15, play: 'b-corner', note: 'Near-post flick, then the short option' },
      { name: 'Defending corners', min: 15, note: 'Three zonal, five marking' }, { name: 'Shape walk-through', min: 15, note: 'Both formations' },
    ] },
  ];

  // name, grad, position, club, town, rating, GPA, admissions read, stage, next step, date, note
  const R = [
    ['Avery Santangelo', 2027, 'GK', 'Lakeshore United', 'Erie, PA', 5, 3.8, 'Likely', 'Applied', 'Call after her Sunday match', '2026-10-12', 'Commanding on crosses. Our top target to follow Maren.'],
    ['Jordan Mbeki', 2027, 'DEF', 'Three Rivers SC', 'Pittsburgh, PA', 4, 3.6, 'Likely', 'Admitted', 'Send financial aid contact', '2026-10-13', 'Reads the game early. Wants biology.'],
    ['Sloane Whitaker', 2027, 'MID', 'Buckeye Elite', 'Columbus, OH', 4, 3.9, 'Likely', 'Committed', '', '', 'Box to box. Roommate match with a current player.'],
    ['Nadia Brzezinski', 2027, 'FWD', 'Niagara Rush', 'Buffalo, NY', 5, 3.3, 'Borderline', 'Visited', 'Ask for senior-year grades', '2026-10-13', 'Finishes with both feet. Loved the campus.'],
    ['Maddie Okonkwo', 2027, 'DEF', 'Lakeshore United', 'Cleveland, OH', 3, 3.7, 'Likely', 'Contacted', 'Invite to visit day', '2026-10-14', 'Left-sided. Quick recovery runs.'],
    ['Quinn Delacroix', 2027, 'MID', 'Capital FC', 'Albany, NY', 4, 3.5, 'Not sent', 'Contacted', 'Send transcript to admissions', '2026-10-16', ''],
    ['Teagan Ruiz', 2027, 'FWD', 'Steel City Juniors', 'Pittsburgh, PA', 3, 3.4, 'Likely', 'Applied', 'Confirm visit-day host', '2026-10-15', 'Wide forward, takes players on.'],
    ['Ivy Marchetti', 2028, 'MID', 'Buckeye Elite', 'Dayton, OH', 4, 3.9, 'Not sent', 'Watching', 'Watch at the November showcase', '2026-11-14', 'Plays a year up.'],
    ['Leila Farahani', 2028, 'DEF', 'Niagara Rush', 'Rochester, NY', 3, 3.6, 'Not sent', 'Watching', 'Request full match video', '2026-10-20', ''],
    ['Phoebe Lindholm', 2028, 'GK', 'Capital FC', 'Syracuse, NY', 3, 3.8, 'Not sent', 'Watching', 'Watch at the November showcase', '2026-11-14', ''],
  ];
  const LOG = {
    0: [['2026-10-04', 'Call', 'Head coach', 'Talked roommates and pre-med advising'], ['2026-09-26', 'Campus visit', 'Head coach', 'Watched our match, met three players']],
    1: [['2026-10-08', 'Email', 'Assistant coach', 'Congratulated on admission']],
    2: [['2026-10-01', 'Call', 'Head coach', 'Told us she is in']],
    3: [['2026-10-10', 'Campus visit', 'Head coach', 'Sat in on a psychology class'], ['2026-09-20', 'Watched play', 'Assistant coach', 'Two goals, one with each foot']],
    4: [['2026-10-06', 'Text', 'Assistant coach', 'Shared visit-day dates']],
    5: [['2026-10-02', 'Call', 'Assistant coach', 'Choosing between four schools']],
    6: [['2026-10-05', 'Call', 'Head coach', '']],
    7: [['2026-09-20', 'Watched play', 'Assistant coach', 'Best passer on the field']],
  };
  const recruits = R.map(([name, grad, pos, club, town, rating, gpa, read, stage, next, nextDate, note], i) => ({ id: 'r' + i, name, grad, pos, club, town, rating, gpa, read, stage, next, nextDate, note,
    log: (LOG[i] || []).map(([date, type, by, text]) => ({ date, type, by, text })) }));

  const opps = [
    { id: 'o1', name: 'Wexcombe', date: '2026-10-15', shape: '4-3-3', record: '8\u20133\u20132', seen: 'Watched live once, two full matches on video',
      ball: 'Center backs go long under pressure. Right winger holds the width and always crosses early.',
      noball: 'Press with the front three for 20 minutes, then drop to halfway. Far-side fullback is left alone when they press.',
      sets: 'Corners go near post for a flick. They leave one player up when defending.',
      keys: '#9 strong with her back to goal, dislikes being turned\n#4 starts every attack\n#1 stays on her line',
      plan: 'Play through the free fullback early.\nBridget tight on #9, Kaia covers.\nPut crosses between the keeper and six-yard line.\nExpect tired legs after 70 minutes.' },
    { id: 'o2', name: 'Thornbury', date: '2026-10-21', shape: '3-5-2', record: '5\u20136\u20132', seen: 'One match on video',
      ball: 'Wingbacks provide all the width.', noball: 'Drops into a back five. Space in front of the box.', sets: '', keys: '#10 left footed, drifts right', plan: '' },
    { id: 'o3', name: 'Lowell Point', date: '2026-10-24', shape: '4-4-2', record: '10\u20132\u20131', seen: '', ball: '', noball: '', sets: '', keys: '', plan: '' },
  ];
  const staff = [
    { id: 's1', name: 'Head coach', role: 'Runs the program', access: 'Everything', duties: 'Final say on lineup and commitments' },
    { id: 's2', name: 'Assistant coach', role: 'Recruiting and defense', access: 'Team and recruiting', duties: 'First contact, visit days, back line' },
    { id: 's3', name: 'Goalkeeper coach', role: 'Part time', access: 'Team only', duties: 'Keepers and defensive set pieces' },
    { id: 's4', name: 'Student manager', role: 'Operations', access: 'Schedule and equipment', duties: 'Gear checkout, filming, field setup' },
  ];
  const trips = [
    { id: 't1', title: 'at Wexcombe', date: '2026-10-15', leave: '13:15', back: '23:00', transport: 'Coach bus, 56 seats', hotel: '', budget: 2400, spent: 1850,
      plan: '1:15 pm bus leaves the gym\n4:15 pm arrive and walk the field\n6:00 pm kickoff\n8:30 pm team meal\n11:00 pm back on campus',
      party: ['p1', 'p2', 'p3', 'p4', 'p5', 'p6', 'p7', 'p8', 'p9', 'p10', 'p11', 'p12', 'p14', 'p15', 'p16', 'p17', 'p18', 'p20', 'p22', 'p23'] },
    { id: 't2', title: 'at Lowell Point', date: '2026-10-23', leave: '14:00', back: '19:00', transport: 'Coach bus, 56 seats', hotel: 'Not booked', budget: 6200, spent: 0, plan: 'Friday travel, Saturday 1:00 pm kickoff', party: [] },
  ];
  return {
    v: 1, boards: samples(), tags: [], lib: 2, runSolid: false, level: 'college', team: 'Larkfield Herons', aidBudget: 14, players, events, plans, gear, recruits, opps, staff, trips, feedback: [],
    profile: { name: '', title: 'Head coach', conference: '', field: 'Heron Stadium', style: '' },
    lineup: { shape: '4-3-3', primary: '4-3-3', slots: { '4-3-3': [['p1', 'p22'], ['p3', 'p19'], ['p4', 'p12'], ['p16', 'p5'], ['p2', 'p12'], ['p6', 'p18'], ['p8', 'p14'], ['p10', 'p15'], ['p11', 'p23'], ['p9', 'p17'], ['p7', 'p20']] } },
  };
}
