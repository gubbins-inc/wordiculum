// web/js/definitions.js

const DEF_API = 'https://api.dictionaryapi.dev/api/v2/entries/en/';
const _cache = new Map();

/**
 * Fetch definitions for a word from dictionaryapi.dev.
 * Returns up to 5 definition strings, or [] if not found.
 * Results are cached in memory for the session.
 *
 * @param {string} word - raw game word (may contain * for Qu)
 * @returns {Promise<string[]>}
 */
export async function fetchDefinitions(word) {
  const lookupWord = word.replace(/\*/g, 'qu').toLowerCase();

  if (_cache.has(lookupWord)) return _cache.get(lookupWord);

  try {
    const response = await fetch(`${DEF_API}${encodeURIComponent(lookupWord)}`);

    if (!response.ok) {
      // Try stripping trailing 's' for plurals (e.g. "cats" → "cat")
      if (lookupWord.endsWith('s') && lookupWord.length > 2) {
        const singular = lookupWord.slice(0, -1);
        const result = await fetchDefinitions(singular);
        _cache.set(lookupWord, result); // cache plural too
        return result;
      }
      _cache.set(lookupWord, []);
      return [];
    }

    const data = await response.json();
    const defs = [];

    for (const entry of data) {
      for (const meaning of entry.meanings || []) {
        for (const def of meaning.definitions || []) {
          if (defs.length >= 5) break;
          defs.push(`${meaning.partOfSpeech}: ${def.definition}`);
        }
        if (defs.length >= 5) break;
      }
      if (defs.length >= 5) break;
    }

    _cache.set(lookupWord, defs);
    return defs;
  } catch {
    _cache.set(lookupWord, []);
    return [];
  }
}
