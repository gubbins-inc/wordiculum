// web/js/app.js
import { loadWordlist }                                    from './wordlist.js';
import { generateGrid, findAllWords, createGameState,
         resetGameState, submitWord, wordScore,
         getAdjacentPositions, displayWord }               from './game.js';
import { medalColour, calculateTitles, PINK_MEDAL }        from './scoring.js';
import { getSettings, saveSetting, recordScoreSync,
         getHighScore, getMedals, clearAllData }           from './storage.js';
import {
  renderGrid, updateTileStates, flashTiles,
  updateScoreDisplay, updateCurrentWordDisplay,
  showMessage, renderFoundWords, showDefinition,
  openModal, closeModal, attachGridInput,
  updateBigWordTracker, wordToCircles, showHint,
  updateTileDeadness,
} from './ui.js';

// ─── Stubs (replaced when definitions.js / leaderboard.js land) ──────────────

async function fetchDefinitions(word) {
  try {
    const { fetchDefinitions: fn } = await import('./definitions.js');
    return fn(word);
  } catch {
    return [];
  }
}

async function submitScoreToLeaderboard(uuid, score) {
  try {
    const { submitScore } = await import('./leaderboard.js');
    return submitScore(uuid, score, 1);
  } catch {
    return null;
  }
}

async function fetchLeaderboardScores() {
  try {
    const { fetchLeaderboard } = await import('./leaderboard.js');
    return fetchLeaderboard(1);
  } catch {
    return { scores: [], error: 'Leaderboard not yet available' };
  }
}

async function registerPlayerOnServer(uuid, nickname) {
  try {
    const { registerPlayer } = await import('./leaderboard.js');
    return registerPlayer(uuid, nickname);
  } catch {
    return false;
  }
}

// ─── DOM references ───────────────────────────────────────────────────────────

const loadingScreen    = document.getElementById('loading-screen');
const gridEl           = document.getElementById('grid');
const scoreEl          = document.getElementById('score-display');
const wordCountEl      = document.getElementById('word-count-display');
const currentWordEl    = document.getElementById('current-word-display');
const messageEl        = document.getElementById('message-display');
const foundWordsListEl = document.getElementById('found-words-list');
const definitionEl     = document.getElementById('definition-display');
const modalOverlay     = document.getElementById('modal-overlay');
const modalContent     = document.getElementById('modal-content');
const btnNewGame        = document.getElementById('btn-new-game');
const btnEndGame        = document.getElementById('btn-end-game');
const btnUndo           = document.getElementById('btn-undo');
const btnSubmit         = document.getElementById('btn-submit');
const btnClear          = document.getElementById('btn-clear');
const btnHint           = document.getElementById('btn-hint');
const btnLeaderboard    = document.getElementById('btn-leaderboard');
const btnSettings       = document.getElementById('btn-settings');
const bigWordTracker    = document.getElementById('big-word-tracker');
const trackerFillEl     = document.getElementById('tracker-bar-fill');
const trackerMarkersEl  = document.getElementById('tracker-markers');
const trackerCrownEl    = document.getElementById('tracker-crown');

// ─── App state ────────────────────────────────────────────────────────────────

// ─── Hints + big word tracker ─────────────────────────────────────────────────
const HINT_THRESHOLD    = 88;  // % of max score to unlock hints
const FIRST_LETTER_REVEAL = 5; // reveal first letter when ≤ this many words unfound

let bigWordThreshold = 5;      // words longer than this count as "big"
let bigWords         = [];     // subset of allWords that are "big"
let maxScore         = 0;      // sum of wordScore for all words in grid
let hintIndex        = 0;      // which unfound word to hint next
let hintDefLevel     = 0;      // cycles through definitions 0-4

let wordSet, trie;
let tiles = [];
let gameState = createGameState();
let detachInput = null;
let settings = getSettings();

// ─── Game flow ────────────────────────────────────────────────────────────────

async function startNewGame() {
  resetGameState(gameState);
  gameState.wordLengthMin = settings.wordLengthMin;

  const { grid, diceGrid } = generateGrid();
  gameState.grid     = grid;
  gameState.diceGrid = diceGrid;

  // Fix 1: filter by min word length (effective length counts * as 2)
  const minLen = gameState.wordLengthMin;
  gameState.allWords = findAllWords(grid, trie).filter(w => {
    const effectiveLen = w.word.length + [...w.word].filter(c => c === '*').length;
    return effectiveLen >= minLen;
  });

  gameState.state = 'playing';

  if (detachInput) detachInput.detach();
  tiles = renderGrid(gridEl, grid);
  detachInput = attachGridInput(
    gridEl, tiles,
    handleSelectionChange,
    handleSubmit,
    handleUndo,
  );

  // Fix 3: build initial position counts for dead-letter tracking
  const counts = {};
  for (let r = 0; r < 4; r++)
    for (let c = 0; c < 4; c++)
      counts[`${r},${c}`] = 0;
  for (const wordObj of gameState.allWords)
    for (const [r, c] of wordObj.path)
      counts[`${r},${c}`]++;
  gameState.positionCounts = counts;
  updateTileDeadness(tiles, gameState.positionCounts);

  // Big word tracker setup
  const maxLen = gameState.allWords.length
    ? Math.max(...gameState.allWords.map(w => w.word.length))
    : 0;
  bigWordThreshold = maxLen > 5 ? 5 : Math.max(maxLen - 1, 2);
  bigWords = gameState.allWords.filter(w => w.word.length > bigWordThreshold);
  maxScore = gameState.allWords.reduce((sum, w) => sum + wordScore(w.word), 0);
  hintIndex    = 0;
  hintDefLevel = 0;

  if (bigWords.length > 0) {
    bigWordTracker.removeAttribute('hidden');
    updateBigWordTracker(trackerFillEl, trackerMarkersEl, trackerCrownEl, 0, bigWords.length);
  } else {
    bigWordTracker.setAttribute('hidden', '');
  }

  btnHint.disabled = true;
  btnEndGame.removeAttribute('hidden');

  updateScoreDisplay(scoreEl, wordCountEl, 0, 0, gameState.allWords.length);
  foundWordsListEl.innerHTML = '';
  definitionEl.textContent   = '';
  currentWordEl.textContent  = '';
  messageEl.textContent      = '';
}

function buildAdjacentSet(selectedPositions) {
  if (!selectedPositions.length) return new Set();
  const [lr, lc] = selectedPositions[selectedPositions.length - 1];
  const selectedKeys = new Set(selectedPositions.map(([r, c]) => `${r},${c}`));
  const adjacent = new Set();
  for (const [ar, ac] of getAdjacentPositions(lr, lc)) {
    const key = `${ar},${ac}`;
    if (!selectedKeys.has(key)) adjacent.add(key);
  }
  return adjacent;
}

function handleSelectionChange(positions) {
  gameState.selectedPositions = positions;
  updateTileStates(tiles, positions, buildAdjacentSet(positions));
  updateCurrentWordDisplay(currentWordEl, positions, gameState.grid);
}

function handleUndo() {
  updateCurrentWordDisplay(currentWordEl, gameState.selectedPositions, gameState.grid);
}

async function handleSubmit() {
  const positions = [...gameState.selectedPositions];
  if (!positions.length) return;

  const result = submitWord(gameState);
  if (detachInput) detachInput.reset();

  switch (result.result) {
    case 'found': {
      flashTiles(tiles, positions, 'correct');
      updateTileStates(tiles, [], new Set());

      // Fix 3: decrement position counts for the found word's path
      const foundEntry = gameState.foundWords.get(result.word);
      if (foundEntry) {
        for (const [r, c] of foundEntry.path) {
          const key = `${r},${c}`;
          gameState.positionCounts[key] = Math.max(0, (gameState.positionCounts[key] || 0) - 1);
        }
        updateTileDeadness(tiles, gameState.positionCounts);
      }

      updateScoreDisplay(
        scoreEl, wordCountEl,
        gameState.totalScore,
        gameState.foundWords.size,
        gameState.allWords.length,
      );
      renderFoundWords(foundWordsListEl, gameState.foundWords, result.word, onWordClick);
      showMessage(messageEl, `+${result.score} — ${displayWord(result.word).toUpperCase()}!`);

      // Fetch definition in background — don't block the game
      fetchDefinitions(result.word).then(defs => {
        showDefinition(definitionEl, result.word, defs);
      });

      // Update big word tracker
      if (bigWords.length > 0) {
        const bigFound = [...gameState.foundWords.keys()]
          .filter(w => w.length > bigWordThreshold).length;
        updateBigWordTracker(trackerFillEl, trackerMarkersEl, trackerCrownEl,
          bigFound, bigWords.length);
      }

      // Unlock hints at HINT_THRESHOLD % of max score, or when few words remain
      if (btnHint.disabled) {
        const scorePct = maxScore > 0 ? (gameState.totalScore / maxScore) * 100 : 0;
        const unfoundCount = gameState.allWords.length - gameState.foundWords.size;
        if (scorePct >= HINT_THRESHOLD || unfoundCount <= 5) {
          btnHint.disabled = false;
          showMessage(messageEl, '💡 Hints unlocked!', 2500);
        }
      }

      // Periodic leaderboard sync every 10 words
      if (settings.leaderboardOptIn && settings.uuid &&
          gameState.foundWords.size % 10 === 0) {
        submitScoreToLeaderboard(settings.uuid, gameState.totalScore).catch(() => {});
      }

      if (gameState.foundWords.size === gameState.allWords.length) {
        setTimeout(endGame, 800);
      }
      break;
    }
    case 'already_found':
      flashTiles(tiles, positions, 'invalid');
      updateTileStates(tiles, [], new Set());
      showMessage(messageEl, 'Already found!');
      break;

    case 'not_valid':
      flashTiles(tiles, positions, 'invalid');
      updateTileStates(tiles, [], new Set());
      showMessage(messageEl, 'Not a valid word.');
      break;

    case 'too_short':
      showMessage(messageEl,
        `Too short! Minimum ${gameState.wordLengthMin} letter${gameState.wordLengthMin === 1 ? '' : 's'}.`);
      break;
  }
}

async function endGame() {
  gameState.state = 'ended';
  btnEndGame.setAttribute('hidden', '');

  const score    = gameState.totalScore;
  const stored   = recordScoreSync(score, PINK_MEDAL[0]);
  const colour   = medalColour(score);
  const titles   = calculateTitles(getMedals(), settings.nickname);

  if (settings.leaderboardOptIn && settings.uuid) {
    submitScoreToLeaderboard(settings.uuid, score).catch(() => {});
  }

  const medalHtml = colour !== 'blank'
    ? `<p class="medal-${colour}" style="font-size:1.1rem;margin:8px 0">
        🏅 ${colour.toUpperCase()} MEDAL!
       </p>`
    : '';

  // Build found / missed word chips
  const foundKeys  = new Set(gameState.foundWords.keys());
  const allSorted  = [...gameState.allWords].sort((a, b) => a.word.localeCompare(b.word));
  const foundWords = allSorted.filter(w => foundKeys.has(w.word));
  const missedWords = allSorted.filter(w => !foundKeys.has(w.word));

  function wordChips(list, cls) {
    return list.map(w =>
      `<span class="endgame-word ${cls}">${displayWord(w.word).toUpperCase()}</span>`
    ).join('');
  }

  const wordRevealHtml = `
    <div class="endgame-section-title">
      Found (${foundWords.length})
    </div>
    <div class="endgame-word-grid">${wordChips(foundWords, 'found')}</div>
    <div class="endgame-section-title">
      Missed (${missedWords.length})
    </div>
    <div class="endgame-word-grid">${wordChips(missedWords, 'missed')}</div>
  `;

  openModal(modalOverlay, modalContent, `
    <button class="modal-close" id="modal-close-btn">✕</button>
    <div class="modal-title">Game Over</div>
    <p>Score: <strong>${score}</strong></p>
    <p>High Score: <strong>${stored.highScore}</strong></p>
    ${medalHtml}
    <p style="margin-top:12px;font-size:0.8rem;color:#888">${titles.fullTitle}</p>
    ${wordRevealHtml}
    <button id="modal-new-game" style="margin-top:16px;padding:8px 18px;
      background:var(--accent);border:none;border-radius:8px;
      color:#fff;cursor:pointer;font-size:1rem;width:100%">
      Play Again
    </button>
  `);

  document.getElementById('modal-close-btn')
    .addEventListener('click', () => closeModal(modalOverlay));
  document.getElementById('modal-new-game')
    .addEventListener('click', () => { closeModal(modalOverlay); startNewGame(); });
}

async function onWordClick(word) {
  const defs = await fetchDefinitions(word);
  showDefinition(definitionEl, word, defs);
}

async function handleHint() {
  // Build sorted list of unfound words (shortest first — fairer hints)
  const unfound = gameState.allWords
    .filter(w => !gameState.foundWords.has(w.word))
    .sort((a, b) => a.word.length - b.word.length);

  if (!unfound.length) {
    showMessage(messageEl, 'All words found!', 2000);
    return;
  }

  const target = unfound[hintIndex % unfound.length];
  const rawWord = target.word;
  const lookupWord = rawWord.replace(/\*/g, 'qu');

  // Circle notation
  let circles = wordToCircles(lookupWord);

  // First letter reveal when few words remain
  const firstLetterNote = unfound.length <= FIRST_LETTER_REVEAL
    ? `First letter: ${lookupWord[0].toUpperCase()}`
    : null;
  if (firstLetterNote) {
    // Replace first circle symbol with the actual letter
    circles = lookupWord[0].toUpperCase() + circles.slice(1);
  }

  // Fetch definition and obfuscate the word in the text
  const defs = await fetchDefinitions(rawWord);
  let definition = defs[hintDefLevel % Math.max(defs.length, 1)] || '';
  if (definition) {
    // Replace the word in the definition text with circles (case-insensitive)
    const circleStr = circles.replace(/ /g, '');
    definition = definition.replace(
      new RegExp(lookupWord.replace(/[-[\]{}()*+?.,\\^$|#\s]/g, '\\$&'), 'gi'),
      circleStr
    );
  }

  showHint(definitionEl, circles, definition, lookupWord.length, firstLetterNote);

  // Advance to next word; cycle definition levels for same word on next pass
  hintIndex    = (hintIndex + 1) % unfound.length;
  hintDefLevel = hintDefLevel < 4 ? hintDefLevel + 1 : 0;
}

// ─── Settings modal ───────────────────────────────────────────────────────────

function showSettingsModal() {
  const s = getSettings();
  openModal(modalOverlay, modalContent, `
    <button class="modal-close" id="modal-close-btn">✕</button>
    <div class="modal-title">Settings</div>

    <div class="setting-row">
      <span>Minimum word length</span>
      <select id="setting-min-length">
        ${[2, 3, 4].map(n =>
          `<option value="${n}"${s.wordLengthMin === n ? ' selected' : ''}>${n}</option>`
        ).join('')}
      </select>
    </div>

    <div class="setting-row">
      <span>High Score</span>
      <span>${getHighScore()}</span>
    </div>

    <div class="setting-row">
      <span>Medals earned</span>
      <span>${getMedals().length}</span>
    </div>

    <div class="setting-row">
      <button id="setting-clear-data"
        style="color:#f44336;background:none;border:1px solid #f44336;
               border-radius:6px;padding:4px 10px;cursor:pointer;">
        Clear all data
      </button>
    </div>
  `);

  document.getElementById('modal-close-btn')
    .addEventListener('click', () => closeModal(modalOverlay));

  document.getElementById('setting-min-length')
    .addEventListener('change', e => {
      const val = +e.target.value;
      saveSetting('wordLengthMin', val);
      settings.wordLengthMin = val;
      gameState.wordLengthMin = val;
    });

  document.getElementById('setting-clear-data')
    .addEventListener('click', () => {
      if (confirm('Clear all scores, medals, and settings? This cannot be undone.')) {
        clearAllData();
        settings = getSettings(); // reload defaults
        closeModal(modalOverlay);
      }
    });
}

// ─── Leaderboard modal ────────────────────────────────────────────────────────

async function showLeaderboardModal() {
  openModal(modalOverlay, modalContent, `
    <button class="modal-close" id="modal-close-btn">✕</button>
    <div class="modal-title">Leaderboard</div>
    <p id="lb-status">Loading…</p>
  `);
  document.getElementById('modal-close-btn')
    .addEventListener('click', () => closeModal(modalOverlay));

  const s = getSettings();

  if (!s.leaderboardOptIn) {
    document.getElementById('lb-status').innerHTML = `
      <p style="margin-bottom:12px">Join the leaderboard to compete globally.</p>
      <input id="lb-nickname" placeholder="Your nickname (public)"
        style="padding:6px;border-radius:6px;border:1px solid #444;
               background:#1a1a2e;color:#fff;width:100%;margin-bottom:10px;">
      <label style="display:flex;gap:8px;align-items:flex-start;font-size:0.85rem">
        <input type="checkbox" id="lb-agree" style="margin-top:3px">
        <span>I agree — my nickname and scores will be publicly visible on the leaderboard.</span>
      </label>
      <button id="lb-optin"
        style="margin-top:14px;padding:8px 16px;background:var(--accent);
               border:none;border-radius:6px;color:#fff;cursor:pointer;width:100%">
        Join Leaderboard
      </button>
    `;

    document.getElementById('lb-optin').addEventListener('click', async () => {
      const nickname = document.getElementById('lb-nickname').value.trim();
      const agreed   = document.getElementById('lb-agree').checked;
      if (!nickname) { alert('Please enter a nickname.'); return; }
      if (!agreed)   { alert('Please agree to the terms.'); return; }

      const uuid = `player_${Date.now().toString(16)}`;
      const ok   = await registerPlayerOnServer(uuid, nickname);
      if (ok) {
        saveSetting('uuid', uuid);
        saveSetting('nickname', nickname);
        saveSetting('leaderboardOptIn', true);
        settings = getSettings();
        closeModal(modalOverlay);
        showLeaderboardModal();
      } else {
        alert('Registration failed — check your connection and try again.');
      }
    });
    return;
  }

  // Opted in — show scores
  const { scores, error } = await fetchLeaderboardScores();
  const lbStatus = document.getElementById('lb-status');
  if (!lbStatus) return; // modal may have been closed

  if (error && !scores.length) {
    lbStatus.textContent = `Could not load leaderboard: ${error}`;
    return;
  }

  const rows = (scores || []).slice(0, 20).map((p, i) =>
    `<tr>
       <td>${i + 1}</td>
       <td>${p.nickname}</td>
       <td>${p.high_score}</td>
     </tr>`
  ).join('');

  lbStatus.innerHTML = `
    <table class="leaderboard-table">
      <thead><tr><th>#</th><th>Player</th><th>Best</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="3">No scores yet</td></tr>'}</tbody>
    </table>
    <p style="margin-top:12px;font-size:0.8rem;color:#888">
      Playing as: <strong>${s.nickname}</strong><br>
      Your high score: <strong>${getHighScore()}</strong>
    </p>
    <button id="lb-leave"
      style="margin-top:10px;padding:4px 12px;background:none;
             border:1px solid #666;border-radius:6px;color:#888;
             cursor:pointer;font-size:0.8rem">
      Leave leaderboard
    </button>
  `;

  document.getElementById('lb-leave').addEventListener('click', () => {
    saveSetting('leaderboardOptIn', false);
    saveSetting('uuid', null);
    saveSetting('nickname', null);
    settings = getSettings();
    closeModal(modalOverlay);
  });
}

// ─── Button handlers ──────────────────────────────────────────────────────────

btnNewGame.addEventListener('click', () => startNewGame());
btnEndGame.addEventListener('click', () => {
  if (gameState.state === 'playing') endGame();
});
btnUndo.addEventListener('click', () => {
  if (gameState.selectedPositions.length) {
    if (detachInput) detachInput.reset(gameState.selectedPositions.slice(0, -1));
  }
});
btnClear.addEventListener('click', () => {
  if (detachInput) detachInput.reset();
});
btnSubmit.addEventListener('click', () => handleSubmit());
btnHint.addEventListener('click', () => handleHint());
btnSettings.addEventListener('click', () => showSettingsModal());
btnLeaderboard.addEventListener('click', () => showLeaderboardModal());

// Close modal when clicking the backdrop
modalOverlay.addEventListener('click', e => {
  if (e.target === modalOverlay) closeModal(modalOverlay);
});

// ─── Keyboard shortcuts ───────────────────────────────────────────────────────

document.addEventListener('keydown', e => {
  // Don't fire shortcuts when typing in an input
  if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return;

  if (e.key === 'Enter' && gameState.selectedPositions.length) {
    handleSubmit();
  } else if (e.key === 'Escape') {
    if (!modalOverlay.classList.contains('hidden')) {
      closeModal(modalOverlay);
    } else {
      gameState.selectedPositions = [];
      handleSelectionChange([]);
    }
  } else if (e.key === 'Backspace') {
    if (gameState.selectedPositions.length) {
      gameState.selectedPositions.pop();
      handleSelectionChange([...gameState.selectedPositions]);
    }
  }
});

// ─── Init ─────────────────────────────────────────────────────────────────────

(async function init() {
  try {
    ({ wordSet, trie } = await loadWordlist('./wordlist.txt'));
    await startNewGame();
    loadingScreen.classList.add('hidden');
  } catch (err) {
    loadingScreen.textContent = `Failed to load: ${err.message}. Try refreshing.`;
    console.error(err);
  }
})();
