// web/js/ui.js
import { displayWord } from './game.js';
import { medalColour } from './scoring.js';

// ─── Grid rendering ───────────────────────────────────────────────────────────

/**
 * Build or rebuild the 4×4 grid of tile elements.
 * Clears the container and appends 16 tile divs in row-major order.
 *
 * @param {HTMLElement} gridEl - the #grid container
 * @param {string[][]} grid - 4×4 letter grid (lowercase, '*' for Qu)
 * @returns {HTMLElement[][]} - 4×4 array of tile elements, tiles[row][col]
 */
export function renderGrid(gridEl, grid) {
  gridEl.innerHTML = '';
  const tiles = [];

  for (let r = 0; r < 4; r++) {
    tiles[r] = [];
    for (let c = 0; c < 4; c++) {
      const letter = grid[r][c];
      const displayLetter = letter === '*' ? 'Qu' : letter.toUpperCase();

      const tile = document.createElement('div');
      tile.className = 'tile';
      tile.dataset.row = r;
      tile.dataset.col = c;
      tile.textContent = displayLetter;
      tile.setAttribute('role', 'gridcell');
      tile.setAttribute('aria-label', `${displayLetter} at row ${r + 1} column ${c + 1}`);

      gridEl.appendChild(tile);
      tiles[r][c] = tile;
    }
  }

  return tiles;
}

/**
 * Apply visual state classes to all tiles.
 *
 * @param {HTMLElement[][]} tiles - 4×4 tile elements
 * @param {Array<[number,number]>} selectedPositions - currently selected [r,c] chain
 * @param {Set<string>} adjacentSet - Set of 'r,c' keys for valid-next-tile highlighting
 */
export function updateTileStates(tiles, selectedPositions, adjacentSet = new Set()) {
  const selectedSet = new Set(selectedPositions.map(([r, c]) => `${r},${c}`));

  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      const tile = tiles[r][c];
      const key = `${r},${c}`;
      tile.classList.remove('selected', 'adjacent');
      if (selectedSet.has(key)) {
        tile.classList.add('selected');
      } else if (adjacentSet.has(key)) {
        tile.classList.add('adjacent');
      }
    }
  }
}

/**
 * Flash selected tiles with a result colour (correct/invalid), then remove all states.
 *
 * @param {HTMLElement[][]} tiles
 * @param {Array<[number,number]>} positions
 * @param {'correct'|'invalid'} resultClass
 * @param {number} durationMs
 */
export function flashTiles(tiles, positions, resultClass, durationMs = 500) {
  for (const [r, c] of positions) {
    tiles[r][c].classList.remove('selected');
    tiles[r][c].classList.add(resultClass);
  }
  setTimeout(() => {
    for (const [r, c] of positions) {
      tiles[r][c].classList.remove(resultClass);
    }
  }, durationMs);
}

// ─── Score + word count ───────────────────────────────────────────────────────

/**
 * Update score and word count display elements.
 */
export function updateScoreDisplay(scoreEl, wordCountEl, totalScore, foundCount, totalCount) {
  scoreEl.textContent = `Score: ${totalScore}`;
  const word = foundCount === 1 ? 'word' : 'words';
  wordCountEl.textContent = `${foundCount} / ${totalCount} ${word}`;
}

// ─── Current word display ─────────────────────────────────────────────────────

/**
 * Show the letters of the current tile selection as a word.
 */
export function updateCurrentWordDisplay(el, selectedPositions, grid) {
  if (!selectedPositions.length) {
    el.textContent = '';
    return;
  }
  const raw = selectedPositions.map(([r, c]) => grid[r][c]).join('');
  el.textContent = displayWord(raw).toUpperCase();
}

// ─── Message display ──────────────────────────────────────────────────────────

/**
 * Show a brief message that auto-clears after durationMs.
 */
export function showMessage(el, text, durationMs = 1800) {
  el.textContent = text;
  clearTimeout(el._msgTimer);
  el._msgTimer = setTimeout(() => { el.textContent = ''; }, durationMs);
}

// ─── Found words list ─────────────────────────────────────────────────────────

/**
 * Re-render the full found words list sorted alphabetically.
 * Newly found word gets the 'new' animation class.
 *
 * @param {HTMLElement} listEl
 * @param {Map<string,object>} foundWords - word → {word, path}
 * @param {string|null} highlightWord - word to animate (most recently found)
 * @param {Function} onWordClick - callback(word) when a list item is clicked
 */
export function renderFoundWords(listEl, foundWords, highlightWord, onWordClick) {
  listEl.innerHTML = '';
  const sorted = [...foundWords.keys()].sort();

  for (const word of sorted) {
    const item = document.createElement('div');
    item.className = 'found-word-item';
    if (word === highlightWord) item.classList.add('new');

    const score = word.length + [...word].filter(ch => ch === '*').length;
    const colour = medalColour(score); // not per-word medal — this is just score colouring
    const scoreSpan = colour !== 'blank'
      ? `<span class="medal-${colour}">${score}pt</span>`
      : `<span>${score}pt</span>`;

    item.innerHTML = `<span>${displayWord(word).toUpperCase()}</span>${scoreSpan}`;
    item.addEventListener('click', () => onWordClick(word));
    listEl.appendChild(item);
  }
}

// ─── Definition display ───────────────────────────────────────────────────────

/**
 * Show word definitions in the definition panel.
 *
 * @param {HTMLElement} el
 * @param {string} word - raw word (may contain *)
 * @param {string[]} definitions - array of definition strings
 */
export function showDefinition(el, word, definitions) {
  if (!definitions || !definitions.length) {
    el.textContent = `No definition found for "${displayWord(word)}".`;
    return;
  }
  const defsHtml = definitions.slice(0, 3)
    .map(d => `<div class="def-line">${d}</div>`)
    .join('');
  el.innerHTML = `<strong>${displayWord(word).toUpperCase()}</strong>${defsHtml}`;
}

// ─── Modal helpers ────────────────────────────────────────────────────────────

export function openModal(overlayEl, contentEl, html) {
  contentEl.innerHTML = html;
  overlayEl.classList.remove('hidden');
}

export function closeModal(overlayEl) {
  overlayEl.classList.add('hidden');
}

// ─── Big word tracker ─────────────────────────────────────────────────────────

/**
 * Update the big-word progress bar.
 *
 * @param {HTMLElement} fillEl        - #tracker-bar-fill
 * @param {HTMLElement} markersEl     - #tracker-markers
 * @param {HTMLElement} crownEl       - #tracker-crown
 * @param {number}      bigFound      - big words found this game
 * @param {number}      bigTotal      - total big words in this grid
 */
export function updateBigWordTracker(fillEl, markersEl, crownEl, bigFound, bigTotal) {
  const pct = bigTotal > 0 ? (bigFound / bigTotal) * 100 : 0;
  fillEl.style.height = `${pct}%`;

  crownEl.classList.toggle('visible', bigTotal > 0 && bigFound >= bigTotal);

  markersEl.innerHTML = '';
  for (let i = 1; i < bigTotal; i++) {
    const marker = document.createElement('div');
    marker.className = 'tracker-marker';
    marker.style.bottom = `${(i / bigTotal) * 100}%`;
    markersEl.appendChild(marker);
  }
}

// ─── Hint display ─────────────────────────────────────────────────────────────

const VOWELS = new Set(['a', 'e', 'i', 'o', 'u']);

/** Convert a word to ○/● circle notation (vowels = ○, consonants = ●). */
export function wordToCircles(word) {
  return [...word].map(c => VOWELS.has(c) ? '○' : '●').join(' ');
}

/**
 * Show a hint in the definition panel.
 *
 * @param {HTMLElement} el            - #definition-display
 * @param {string}      circles       - circle notation string (may have first letter revealed)
 * @param {string}      definition    - definition string or ''
 * @param {number}      wordLength    - effective letter count
 * @param {string|null} firstLetterNote - e.g. 'First letter: C', or null
 */
export function showHint(el, circles, definition, wordLength, firstLetterNote) {
  const safedef = definition
    ? definition.replace(/</g, '&lt;').replace(/>/g, '&gt;')
    : '';
  const defHtml = safedef
    ? `<div class="def-line">${safedef}</div>`
    : `<div class="def-line" style="color:#555">No definition available.</div>`;
  const noteHtml = firstLetterNote
    ? `<div class="hint-note">${firstLetterNote}</div>`
    : '';
  el.innerHTML = `
    <div class="hint-circles">${circles}</div>
    ${defHtml}
    <div class="hint-length">${wordLength} letter${wordLength === 1 ? '' : 's'}</div>
    ${noteHtml}
  `;
}

// ─── Dead letter visualisation ───────────────────────────────────────────────

/**
 * Update each tile's border-radius to reflect how many remaining unfound
 * words still use that position.
 *
 * Mapping  (data-uses attribute drives CSS):
 *   4+  → no attribute set  → normal square tile
 *   3   → one corner rounded
 *   2   → two corners rounded
 *   1   → three corners rounded
 *   0   → full circle, greyed out
 *
 * @param {HTMLElement[][]} tiles
 * @param {Object} positionCounts  - 'r,c' → remaining count (integer ≥ 0)
 */
export function updateTileDeadness(tiles, positionCounts) {
  for (let r = 0; r < 4; r++) {
    for (let c = 0; c < 4; c++) {
      const count = positionCounts[`${r},${c}`] ?? 0;
      if (count >= 4) {
        tiles[r][c].removeAttribute('data-uses');
      } else {
        tiles[r][c].dataset.uses = count;
      }
    }
  }
}

// ─── Pointer input ────────────────────────────────────────────────────────────

/**
 * Attach pointer-based tile selection to the grid.
 * Works for both mouse and touch via the Pointer Events API.
 *
 * Behaviour:
 * - Pointerdown on a tile starts a new selection chain.
 * - Pointermove adds adjacent unvisited tiles to the chain.
 * - Pointerup triggers onSubmit if the chain is non-empty, then resets.
 * - Tapping the last tile in the chain removes it (undo last).
 * - Non-adjacent tiles are silently ignored.
 * - Already-selected tiles (other than the last) are ignored.
 *
 * @param {HTMLElement} gridEl - the #grid container
 * @param {HTMLElement[][]} tiles - 4×4 tile elements
 * @param {Function} onSelectionChange - called with current [r,c][] on every change
 * @param {Function} onSubmit - called with no args when pointer released with a selection
 * @param {Function} onUndo - called with no args when last tile is removed
 * @returns {Function} detach — call to remove all event listeners
 */
export function attachGridInput(gridEl, tiles, onSelectionChange, onSubmit, onUndo) {
  let isDragging = false;
  let currentSelection = [];
  let activePointerId = null;

  function tileFromElement(el) {
    const t = el && el.closest('.tile');
    if (!t) return null;
    return { r: +t.dataset.row, c: +t.dataset.col };
  }

  function isSelected(r, c) {
    return currentSelection.some(([sr, sc]) => sr === r && sc === c);
  }

  function isLastTile(r, c) {
    if (!currentSelection.length) return false;
    const [lr, lc] = currentSelection[currentSelection.length - 1];
    return lr === r && lc === c;
  }

  function isAdjacentToLast(r, c) {
    if (!currentSelection.length) return true; // first tile — always ok
    const [lr, lc] = currentSelection[currentSelection.length - 1];
    return Math.abs(r - lr) <= 1 && Math.abs(c - lc) <= 1 && !(r === lr && c === lc);
  }

  function tryAddTile(r, c) {
    // Tapping the last selected tile removes it
    if (isLastTile(r, c)) {
      currentSelection.pop();
      onSelectionChange([...currentSelection]);
      if (typeof onUndo === 'function') onUndo();
      return;
    }
    // Ignore already-selected tiles (not last) and non-adjacent tiles
    if (isSelected(r, c) || !isAdjacentToLast(r, c)) return;
    currentSelection.push([r, c]);
    onSelectionChange([...currentSelection]);
  }

  function onPointerDown(e) {
    const pos = tileFromElement(e.target);
    if (!pos) return;
    e.preventDefault();
    isDragging = true;
    activePointerId = e.pointerId;
    gridEl.setPointerCapture(e.pointerId);
    tryAddTile(pos.r, pos.c);
  }

  function onPointerMove(e) {
    if (!isDragging || e.pointerId !== activePointerId) return;
    e.preventDefault();
    const el = document.elementFromPoint(e.clientX, e.clientY);
    const pos = tileFromElement(el);
    if (!pos) return;
    tryAddTile(pos.r, pos.c);
  }

  function onPointerUp(e) {
    if (!isDragging || e.pointerId !== activePointerId) return;
    isDragging = false;
    activePointerId = null;
    gridEl.releasePointerCapture(e.pointerId);
    // Selection persists — submit via button or Enter key
  }

  gridEl.addEventListener('pointerdown',   onPointerDown,  { passive: false });
  gridEl.addEventListener('pointermove',   onPointerMove,  { passive: false });
  gridEl.addEventListener('pointerup',     onPointerUp,    { passive: false });
  gridEl.addEventListener('pointercancel', onPointerUp,    { passive: false });

  function detach() {
    gridEl.removeEventListener('pointerdown',   onPointerDown);
    gridEl.removeEventListener('pointermove',   onPointerMove);
    gridEl.removeEventListener('pointerup',     onPointerUp);
    gridEl.removeEventListener('pointercancel', onPointerUp);
  }

  function reset(newSelection = []) {
    currentSelection = [...newSelection];
    onSelectionChange([...currentSelection]);
  }

  return { detach, reset };
}
