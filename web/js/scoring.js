// web/js/scoring.js
// Port of src/scoring.py and constants from src/config.py

export const MEDAL_POINTS = { pink: 1, purple: 2, gold: 3 };

export const PINK_MEDAL   = [75, 125];
export const PURPLE_MEDAL = [126, 200];
export const GOLD_MEDAL   = [201, Infinity];

const RANK_TITLES = {
  5:  'Neophyte',
  10: 'Initiate',
  15: 'Journeyman',
  20: 'Champion',
  30: 'Master',
  40: 'Grandmaster',
  50: 'Supreme Master',
};

const PRESTIGE_TITLES = {
  gold: {
    3: 'Celebrated',
    5: 'Illustrious',
    7: 'Venerated',
    10: 'Legendary',
  },
  purple: {
    5: 'Notable',
    10: 'Distinguished',
    15: 'Renowned',
  },
  pink: {
    10: 'Dedicated',
    20: 'Persistent',
    30: 'Tireless',
  },
};

const PEERAGE_TITLES = {
  300: 'Sage',
  400: 'Warden',
  500: 'Regent',
  600: 'Chancellor',
  700: 'Oracle',
  800: 'Elder',
};

const ROLE_TITLES = {
  // Supreme Master combinations
  'Supreme Master|Legendary': 'Word-Summoner Extraordinaire',
  'Supreme Master|Illustrious': 'Word-Summoner',
  'Supreme Master|Venerated': 'Word-Spinner',
  'Supreme Master|Celebrated': 'Word-Sage',
  'Supreme Master|Renowned': 'Word-Diviner',
  'Supreme Master|Distinguished': 'Word-Explorer',
  'Supreme Master|Notable': 'Word-Curator',
  'Supreme Master|Tireless': 'Word-Tender',
  'Supreme Master|Persistent': 'Word-Grinder',
  'Supreme Master|Dedicated': 'Word-Ambassador',

  // Grandmaster combinations
  'Grandmaster|Legendary': 'Word-Hunter Extraordinaire',
  'Grandmaster|Illustrious': 'Word-Hunter',
  'Grandmaster|Venerated': 'Word-Technician',
  'Grandmaster|Celebrated': 'Word-Engineer',
  'Grandmaster|Renowned': 'Word-Worrier',
  'Grandmaster|Distinguished': 'Word-Tracker',
  'Grandmaster|Notable': 'Word-Ranger',
  'Grandmaster|Tireless': 'Word-Assassin',
  'Grandmaster|Persistent': 'Word-Overseer',
  'Grandmaster|Dedicated': 'Word-Pioneer',

  // Master combinations
  'Master|Legendary': 'Word-Finder Extraordinaire',
  'Master|Illustrious': 'Word-Finder',
  'Master|Venerated': 'Word-Rescuer',
  'Master|Celebrated': 'Word-Stalker',
  'Master|Renowned': 'Word-Chaser',
  'Master|Distinguished': 'Word-Wrestler',
  'Master|Notable': 'Word-Hurdler',
  'Master|Tireless': 'Word-Tamer',
  'Master|Persistent': 'Word-Keeper',
  'Master|Dedicated': 'Word-Bandit',

  // Champion combinations
  'Champion|Legendary': 'Word-Seeker Extraordinaire',
  'Champion|Illustrious': 'Word-Seeker',
  'Champion|Venerated': 'Word-Weaver',
  'Champion|Celebrated': 'Word-Sculptor',
  'Champion|Renowned': 'Word-Artisan',
  'Champion|Distinguished': 'Word-Sentinel',
  'Champion|Notable': 'Word-Guardian',
  'Champion|Tireless': 'Word-Wanderer',
  'Champion|Persistent': 'Word-Scout',
  'Champion|Dedicated': 'Word-Nomad',

  // Journeyman combinations
  'Journeyman|Legendary': 'Word-Smith Extraordinaire',
  'Journeyman|Illustrious': 'Word-Smith',
  'Journeyman|Venerated': 'Word-Crafter',
  'Journeyman|Celebrated': 'Word-Forger',
  'Journeyman|Renowned': 'Word-Mason',
  'Journeyman|Distinguished': 'Word-Builder',
  'Journeyman|Notable': 'Word-Shaper',
  'Journeyman|Tireless': 'Word-Apprentice',
  'Journeyman|Persistent': 'Word-Student',
  'Journeyman|Dedicated': 'Word-Novice',

  // Initiate combinations
  'Initiate|Legendary': 'Word-Walker Extraordinaire',
  'Initiate|Illustrious': 'Word-Walker',
  'Initiate|Venerated': 'Word-Gatherer',
  'Initiate|Celebrated': 'Word-Collector',
  'Initiate|Renowned': 'Word-Seeker',
  'Initiate|Distinguished': 'Word-Follower',
  'Initiate|Notable': 'Word-Pupil',
  'Initiate|Tireless': 'Word-Aspirant',
  'Initiate|Persistent': 'Word-Initiate',
  'Initiate|Dedicated': 'Word-Acolyte',

  // Neophyte combinations
  'Neophyte|Legendary': 'Word-Dreamer Extraordinaire',
  'Neophyte|Illustrious': 'Word-Dreamer',
  'Neophyte|Venerated': 'Word-Watcher',
  'Neophyte|Celebrated': 'Word-Observer',
  'Neophyte|Renowned': 'Word-Listener',
  'Neophyte|Distinguished': 'Word-Reader',
  'Neophyte|Notable': 'Word-Beginner',
  'Neophyte|Tireless': 'Word-Enthusiast',
  'Neophyte|Persistent': 'Word-Admirer',
  'Neophyte|Dedicated': 'Word-Devotee',
};

const NAMELIST = [
  'Willy Wordsworth',
  'Lexi Con',
  'Synn Tachs',
  'Ada Verb',
  'Dev Inijun',
  'Miss P. Elling',
  'Ann T. Nym',
  'Sy Nonnym',
  'Vera Bose',
  'Sim E. Lee',
  'Thea Saurus',
  'Cal Igraphy',
  'Dee Scription',
  'Emma Phasis',
  'Connie Tation',
  'Cliff Notes',
  "Phil O'Logy",
  'Par Agraff',
  'Sy Mantic',
  'Etta Mology',
  'Sue Ficks',
  'Perry Odd',
  'Cole On',
  'Otto Correct',
];

/**
 * Determine medal colour based on score.
 * @param {number} score - integer score value
 * @returns {'gold'|'purple'|'pink'|'blank'} medal colour
 */
export function medalColour(score) {
  if (score >= GOLD_MEDAL[0] && score <= GOLD_MEDAL[1])              return 'gold';
  if (score >= PURPLE_MEDAL[0] && score <= PURPLE_MEDAL[1])          return 'purple';
  if (score >= PINK_MEDAL[0] && score <= PINK_MEDAL[1])              return 'pink';
  return 'blank';
}

/**
 * Calculate all titles based on medal collection.
 * Port of calculate_titles() from scoring.py.
 * @param {number[]} medals - array of scores that earned medals
 * @param {string|null} nickname - player nickname (falls back to random name)
 * @returns {Object} Complete title information
 */
export function calculateTitles(medals, nickname = null) {
  // Group medals by type
  const gold   = medals.filter(s => s >= GOLD_MEDAL[0]);
  const purple = medals.filter(s => s >= PURPLE_MEDAL[0] && s <= PURPLE_MEDAL[1]);
  const pink   = medals.filter(s => s >= PINK_MEDAL[0] && s <= PINK_MEDAL[1]);

  // Calculate total points
  const totalPoints = (gold.length * MEDAL_POINTS.gold +
                       purple.length * MEDAL_POINTS.purple +
                       pink.length * MEDAL_POINTS.pink);

  // Determine rank title — highest threshold met
  let rankTitle = 'Novice';
  for (const [pts, title] of Object.entries(RANK_TITLES).sort((a, b) => +a[0] - +b[0])) {
    if (totalPoints >= +pts) rankTitle = title;
  }

  // Determine prestige title — gold beats purple beats pink
  let prestigeTitle = null;
  for (const [count, title] of Object.entries(PRESTIGE_TITLES.gold).sort((a, b) => +a[0] - +b[0])) {
    if (gold.length >= +count) prestigeTitle = title;
  }
  if (!prestigeTitle) {
    for (const [count, title] of Object.entries(PRESTIGE_TITLES.purple).sort((a, b) => +a[0] - +b[0])) {
      if (purple.length >= +count) prestigeTitle = title;
    }
  }
  if (!prestigeTitle) {
    for (const [count, title] of Object.entries(PRESTIGE_TITLES.pink).sort((a, b) => +a[0] - +b[0])) {
      if (pink.length >= +count) prestigeTitle = title;
    }
  }

  // Determine peerage — based on highest score ever
  let peerage = null;
  const highestScore = medals.length ? Math.max(...medals) : 0;
  for (const [score, title] of Object.entries(PEERAGE_TITLES).sort((a, b) => +a[0] - +b[0])) {
    if (highestScore >= +score) peerage = title;
  }

  // Determine role title — rank + prestige combo
  const roleKey = `${rankTitle}|${prestigeTitle}`;
  const roleTitle = ROLE_TITLES[roleKey] || 'Word Whisperer';

  // Determine name
  const name = nickname || NAMELIST[Math.floor(Math.random() * NAMELIST.length)];
  const addThe = prestigeTitle ? 'The ' : '';

  return {
    fullTitle:   [addThe + (prestigeTitle || ''), peerage || '', name].filter(Boolean).join(' ') + `, ${rankTitle} ${roleTitle}`,
    rank:        rankTitle,
    prestige:    prestigeTitle,
    peerage,
    role:        roleTitle,
    totalPoints,
    medalCounts: {
      gold: gold.length,
      purple: purple.length,
      pink: pink.length,
    },
  };
}
