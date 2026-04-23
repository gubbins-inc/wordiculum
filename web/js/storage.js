// web/js/storage.js

const STORAGE_KEY = 'wordiculum_v1';

const DEFAULTS = {
  theme: 'dark',
  wordLengthMin: 2,
  highScore: 0,
  medals: [],            // number[] — all medal scores earned
  nickname: null,
  uuid: null,
  leaderboardOptIn: false,
};

function load() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULTS };
    return { ...DEFAULTS, ...JSON.parse(raw) };
  } catch {
    return { ...DEFAULTS };
  }
}

function save(data) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
  } catch {
    console.warn('localStorage write failed');
  }
}

export function getSettings() {
  return load();
}

export function saveSetting(key, value) {
  const data = load();
  data[key] = value;
  save(data);
}

/**
 * Record a game score. Updates highScore if beaten. Appends to medals if >= pinkMin.
 * @param {number} score
 * @param {number} pinkMin - minimum score for a medal (default 75)
 * @returns {object} updated storage data
 */
export function recordScoreSync(score, pinkMin = 75) {
  const data = load();
  if (score > data.highScore) data.highScore = score;
  if (score >= pinkMin) data.medals = [...(data.medals || []), score];
  save(data);
  return data;
}

export function getHighScore() {
  return load().highScore;
}

export function getMedals() {
  return load().medals || [];
}

export function clearAllData() {
  localStorage.removeItem(STORAGE_KEY);
}
