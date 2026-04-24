"""
Filter wordlist.txt to only include words that have WordNet definitions.
Mirrors the remove_undefined_words logic from game_logic.py.
Writes the filtered list back to both src/assets/wordlist.txt and web/wordlist.txt.
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
WORDNET_PATH = BASE_DIR / "src" / "assets" / "corpora" / "wordnet"
WORDLIST_SRC  = BASE_DIR / "src" / "assets" / "wordlist.txt"
WORDLIST_WEB  = BASE_DIR / "web" / "wordlist.txt"

POS_INDEX_FILES = ["index.noun", "index.verb", "index.adj", "index.adv"]


def build_wordnet_index(wordnet_path):
    index = set()
    for fname in POS_INDEX_FILES:
        fpath = os.path.join(wordnet_path, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith(" "):
                        continue
                    parts = line.split()
                    if parts:
                        index.add(parts[0])
        except FileNotFoundError:
            print(f"  Warning: {fpath} not found, skipping.")
    return index


def has_definition(word, wn_index):
    """True if word (or its de-pluralised form) is in WordNet."""
    w = word.replace("*", "qu")
    if w in wn_index:
        return True
    # Try without trailing 's' (plurals / 3rd-person verbs)
    if w.endswith("s") and w[:-1] in wn_index:
        return True
    return False


def main():
    print(f"Loading WordNet index from {WORDNET_PATH} …")
    wn_index = build_wordnet_index(WORDNET_PATH)
    print(f"  {len(wn_index):,} entries indexed.")

    with open(WORDLIST_SRC, "r", encoding="utf-8") as f:
        words = [ln.strip() for ln in f if ln.strip()]

    print(f"Wordlist: {len(words):,} words before filtering.")

    kept    = [w for w in words if has_definition(w, wn_index)]
    removed = len(words) - len(kept)

    print(f"  Kept {len(kept):,} words ({removed:,} removed — no definition).")

    for dest in (WORDLIST_SRC, WORDLIST_WEB):
        with open(dest, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(kept) + "\n")
        print(f"  Written → {dest}")


if __name__ == "__main__":
    main()
