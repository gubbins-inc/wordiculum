// web/js/trie.js

export class TrieNode {
  constructor() {
    this.children = {};     // char → TrieNode
    this.endOfWord = false;
  }
}

export class Trie {
  constructor() {
    this.root = new TrieNode();
  }

  insert(word) {
    let node = this.root;
    for (const char of word) {
      if (!node.children[char]) {
        node.children[char] = new TrieNode();
      }
      node = node.children[char];
    }
    node.endOfWord = true;
  }

  /** Returns true if any word in the trie starts with this prefix. */
  hasPrefix(prefix) {
    let node = this.root;
    for (const char of prefix) {
      if (!node.children[char]) return false;
      node = node.children[char];
    }
    return true;
  }

  /** Returns true if this exact word exists in the trie. */
  hasWord(word) {
    let node = this.root;
    for (const char of word) {
      if (!node.children[char]) return false;
      node = node.children[char];
    }
    return node.endOfWord;
  }
}

/** Build a Trie from a Set or iterable of words. */
export function buildTrie(wordSet) {
  const trie = new Trie();
  for (const word of wordSet) {
    trie.insert(word);
  }
  return trie;
}
