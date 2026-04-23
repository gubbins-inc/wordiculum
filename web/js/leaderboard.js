// web/js/leaderboard.js

const API_URL = 'https://www.wordiculum.com/api/leaderboard_api.php';
const API_KEY = 'wrd_pk_7f9a8b3c4d2e1f0';

const HEADERS = {
  'Content-Type': 'application/json',
  'X-API-Key': API_KEY,
};

async function apiPost(body) {
  try {
    const response = await fetch(API_URL, {
      method: 'POST',
      headers: HEADERS,
      body: JSON.stringify(body),
    });
    if (!response.ok) return { error: `HTTP ${response.status}` };
    return response.json();
  } catch (e) {
    return { error: e.message };
  }
}

async function apiGet(params) {
  try {
    const qs = new URLSearchParams(params).toString();
    const response = await fetch(`${API_URL}?${qs}`, { headers: HEADERS });
    if (!response.ok) return { error: `HTTP ${response.status}` };
    return response.json();
  } catch (e) {
    return { error: e.message };
  }
}

/**
 * Register a new player.
 * @param {string} uuid
 * @param {string} nickname
 * @returns {Promise<boolean>} true on success
 */
export async function registerPlayer(uuid, nickname) {
  const result = await apiPost({
    type: 'register',
    player_id: uuid,
    nickname,
    opted_in: true,
  });
  return result?.status === 'success';
}

/**
 * Submit a score for a game mode.
 * @param {string} uuid
 * @param {number} score
 * @param {number} modeId - 1 = Classic
 */
export async function submitScore(uuid, score, modeId = 1) {
  return apiPost({ type: 'score', player_id: uuid, mode_id: modeId, score });
}

/**
 * Sync the player's full medal array to the server.
 * @param {string} uuid
 * @param {number[]} medals
 */
export async function submitMedals(uuid, medals) {
  return apiPost({ type: 'medal_sync', player_id: uuid, medals });
}

/**
 * Fetch the leaderboard for a game mode.
 * @param {number} modeId - 1 = Classic
 * @returns {Promise<{scores: Array, error: string|null}>}
 */
export async function fetchLeaderboard(modeId = 1) {
  const result = await apiGet({
    type: 'leaderboard',
    mode_id: modeId,
    ranking_type: 'high_score',
  });
  if (result.error) return { scores: [], error: result.error };
  return { scores: result.scores || [], error: null };
}

/**
 * Remove all player data from the server (GDPR scrub).
 * @param {string} uuid
 * @returns {Promise<boolean>} true on success
 */
export async function scrubPlayer(uuid) {
  const result = await apiPost({ type: 'scrub', player_id: uuid });
  return result?.status === 'success';
}
