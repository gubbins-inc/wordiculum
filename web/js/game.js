// web/js/game.js

// ─── Constants ───────────────────────────────────────────────────────────────

export const DICE = [
  'AAEEGN', 'ELRTTY', 'AOOTTW', 'ABBJOO',
  'EHRTVW', 'CIMOTU', 'DISTTY', 'EIOSST',
  'DELRVY', 'ACHOPS', 'HIMNQU', 'EEINSU',
  'EEGHNW', 'AFFKPS', 'HLNNRZ', 'DEILRX',
];

export const MEDAL_THRESHOLDS = {
  pink:   [75, 125],
  purple: [126, 200],
  gold:   [201, Infinity],
};

// ─── Grid generation ─────────────────────────────────────────────────────────

function shuffle(arr) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

/**
 * Generate a new 4×4 grid.
 * Returns { grid: string[][], diceGrid: number[][] }
 * grid[row][col] is a lowercase letter, or '*' for Qu.
 */
export function generateGrid() {
  const dice = DICE.map((faces, idx) => ({ faces, idx: idx + 1 }));
  shuffle(dice);

  const grid = [];
  const diceGrid = [];

  for (let r = 0; r < 4; r++) {
    const rowLetters = [];
    const rowDice = [];
    for (let c = 0; c < 4; c++) {
      const die = dice[r * 4 + c];
      const face = die.faces[Math.floor(Math.random() * 6)].toLowerCase();
      rowLetters.push(face === 'q' ? '*' : face);
      rowDice.push(die.idx);
    }
    grid.push(rowLetters);
    diceGrid.push(rowDice);
  }

  return { grid, diceGrid };
}

function makeQGrid(grid) {
  return grid.map(row => row.map(cell => cell === '*' ? 'q' : cell));
}

// ─── DFS word finder ─────────────────────────────────────────────────────────

const DIRECTIONS = [
  [-1,-1],[-1,0],[-1,1],
  [ 0,-1],        [0,1],
  [ 1,-1],[ 1,0],[ 1,1],
];

function dfsFind(grid, visited, trieNode, r, c, path, results, seen) {
  if (r < 0 || r > 3 || c < 0 || c > 3) return;
  if (visited[r][c]) return;
  const char = grid[r][c];
  if (!trieNode.children[char]) return;

  visited[r][c] = true;
  path.push([r, c]);
  const nextNode = trieNode.children[char];

  if (nextNode.endOfWord) {
    const word = path.map(([pr, pc]) => grid[pr][pc]).join('');
    if (!seen.has(word)) {
      seen.add(word);
      results.push({ word, path: path.map(p => [...p]) });
    }
  }

  for (const [dr, dc] of DIRECTIONS) {
    dfsFind(grid, visited, nextNode, r + dr, c + dc, path, results, seen);
  }

  path.pop();
  visited[r][c] = false;
}

/**
 * Find all valid words in the grid using the Trie.
 * Searches both the raw grid and the q-substituted grid to handle Qu tiles.
 * Returns Array<{word: string, path: [number,number][]}>
 */
export function findAllWords(grid, trie) {
  const qGrid = makeQGrid(grid);
  const results = [];
  const seen = new Set();

  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      const visited1 = Array.from({ length: 4 }, () => Array(4).fill(false));
      dfsFind(grid,  visited1, trie.root, r, c, [], results, seen);

      const visited2 = Array.from({ length: 4 }, () => Array(4).fill(false));
      dfsFind(qGrid, visited2, trie.root, r, c, [], results, seen);
    }
  }

  return results;
}

// ─── Score calculation ────────────────────────────────────────────────────────

/**
 * Score for a single word. '*' counts as 2 (Qu = two letters, one char).
 */
export function wordScore(word) {
  let score = word.length;
  for (const ch of word) {
    if (ch === '*') score += 1;
  }
  return score;
}

// ─── Adjacency ────────────────────────────────────────────────────────────────

/**
 * Returns adjacent [r,c] positions for a given cell in a 4×4 grid.
 */
export function getAdjacentPositions(r, c) {
  const result = [];
  for (const [dr, dc] of DIRECTIONS) {
    const nr = r + dr, nc = c + dc;
    if (nr >= 0 && nr < 4 && nc >= 0 && nc < 4) {
      result.push([nr, nc]);
    }
  }
  return result;
}

// ─── Display helpers ──────────────────────────────────────────────────────────

/** Convert raw word to display form — '*' → 'qu'. */
export function displayWord(word) {
  return word.replace(/\*/g, 'qu');
}

// ─── Game state ───────────────────────────────────────────────────────────────

export function createGameState() {
  return {
    grid: null,
    diceGrid: null,
    allWords: [],
    foundWords: new Map(),        // word → {word, path}
    selectedPositions: [],        // [r,c][] current tile chain
    totalScore: 0,
    wordLengthMin: 2,
    positionCounts: {},           // 'r,c' → remaining words that use this position
    state: 'idle',                // 'idle' | 'playing' | 'ended'
  };
}

export function resetGameState(state) {
  state.allWords = [];
  state.foundWords = new Map();
  state.selectedPositions = [];
  state.totalScore = 0;
  state.positionCounts = {};
  state.state = 'idle';
}

/**
 * Attempt to submit the current tile selection as a word.
 * Returns { result: 'found'|'already_found'|'not_valid'|'too_short', word, score }
 */
export function submitWord(state) {
  const rawWord = state.selectedPositions
    .map(([r, c]) => state.grid[r][c])
    .join('');

  // Score counts * as 2
  const effectiveLength = rawWord.length + [...rawWord].filter(c => c === '*').length;
  if (effectiveLength < state.wordLengthMin) {
    return { result: 'too_short', word: rawWord, score: 0 };
  }

  const qWord = rawWord.replace(/\*/g, 'q');
  const candidates = [rawWord, qWord];

  // Check all candidates for already_found first — prevents double-scoring Qu-words
  for (const candidate of candidates) {
    if (state.foundWords.has(candidate)) {
      return { result: 'already_found', word: candidate, score: 0 };
    }
  }

  // Then check allWords
  for (const candidate of candidates) {
    const match = state.allWords.find(w => w.word === candidate);
    if (match) {
      const score = wordScore(rawWord); // always score rawWord so * bonus applies
      state.totalScore += score;
      state.foundWords.set(candidate, match);
      return { result: 'found', word: candidate, score };
    }
  }

  return { result: 'not_valid', word: rawWord, score: 0 };
}
