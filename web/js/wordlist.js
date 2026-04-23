// web/js/wordlist.js
import { buildTrie } from './trie.js';

let _wordSet = null;
let _trie    = null;

/**
 * Load the wordlist from a URL, build a Set and a Trie. Cached after first call.
 * @param {string} url - path to wordlist.txt (default './wordlist.txt')
 * @returns {Promise<{ wordSet: Set<string>, trie: import('./trie.js').Trie }>}
 */
export async function loadWordlist(url = './wordlist.txt') {
  if (_wordSet) return { wordSet: _wordSet, trie: _trie };

  const response = await fetch(url);
  if (!response.ok) throw new Error(`Failed to load wordlist: ${response.status}`);

  const text = await response.text();
  _wordSet = new Set(
    text.split('\n').map(w => w.trim().toLowerCase()).filter(Boolean)
  );
  _trie = buildTrie(_wordSet);

  console.log(`Wordlist loaded: ${_wordSet.size} words`);
  return { wordSet: _wordSet, trie: _trie };
}
