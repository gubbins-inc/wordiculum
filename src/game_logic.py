"""
Wordiculum game logic module.

Contains all game logic with zero flet dependencies: Trie data structures,
WordiculumGame class, word lookup, and dictionary creation.
"""
import asyncio
import os
import random
import threading

from config import ASSETS_DIR, WORDNET_PATH

# Pre-built WordNet index: {word: [(pos, [offset_strings]), ...]}
_wordnet_index = None
_wordnet_lock = threading.Lock()


def _build_wordnet_index(wordnet_path):
    """Build an in-memory index from all WordNet index files.

    Parses all 4 POS index files once and returns a dict mapping each word
    to its parts of speech and synset offsets. This replaces the per-lookup
    linear scan (~155k lines) with an O(1) dict lookup.
    """
    pos_files = {
        'noun': 'index.noun',
        'verb': 'index.verb',
        'adj': 'index.adj',
        'adv': 'index.adv',
    }
    index = {}
    for pos, index_file in pos_files.items():
        index_path = os.path.join(wordnet_path, index_file)
        try:
            with open(index_path, 'r') as f:
                for line in f:
                    if line.startswith(' '):
                        continue  # Skip header/license lines
                    parts = line.split()
                    if len(parts) >= 4:
                        word = parts[0]
                        offsets = [o for o in parts[3:] if o.isdigit()]
                        if offsets:
                            if word not in index:
                                index[word] = []
                            index[word].append((pos, offsets))
        except FileNotFoundError:
            continue
    return index


def _get_wordnet_index(wordnet_path):
    """Get or build the cached WordNet index."""
    global _wordnet_index
    if _wordnet_index is None:
        with _wordnet_lock:
            if _wordnet_index is None:
                _wordnet_index = _build_wordnet_index(wordnet_path)
    return _wordnet_index


def lookup_wordnet(word, wordnet_path):
    """Look up definitions of a word in WordNet.

    Uses a pre-built in-memory index for O(1) word lookup, then seeks
    directly to synset offsets in data files for definitions.
    """
    index = _get_wordnet_index(wordnet_path)
    entries = index.get(word)
    if not entries:
        return []

    pos_data_files = {
        'noun': 'data.noun',
        'verb': 'data.verb',
        'adj': 'data.adj',
        'adv': 'data.adv',
    }

    results = []
    for pos, offsets in entries:
        data_path = os.path.join(wordnet_path, pos_data_files[pos])
        try:
            with open(data_path, 'r') as dt_file:
                for offset in offsets:
                    try:
                        dt_file.seek(int(offset))
                        synset_line = dt_file.readline()
                        parts = synset_line.split('|')
                        if len(parts) > 1:
                            results.append((pos, parts[1].strip()))
                    except ValueError:
                        continue
        except FileNotFoundError:
            continue
    return results


def _fetch_definition(word):
    wordtodefine = word.replace("*", "qu")
    definitions = lookup_wordnet(wordtodefine, WORDNET_PATH)

    if not definitions:
        # Try without the last letter (for plurals)
        # but only if the last letter is an 's'
        if wordtodefine.endswith('s'):
            wordtodefine = wordtodefine[:-1]  # Remove the last letter
            definitions = lookup_wordnet(wordtodefine, WORDNET_PATH)

    if definitions:
        # Convert definitions to formatted strings
        formatted_defs = [
            f"{pos.capitalize()}: {definition}" for pos, definition in definitions]

        # If we have fewer than 5 definitions, fill with random selections from existing ones
        while len(formatted_defs) < 5:
            formatted_defs.append(random.choice(formatted_defs))

        # If we have more than 5, randomly select 5
        if len(formatted_defs) > 5:
            formatted_defs = random.sample(formatted_defs, 5)

        return formatted_defs
    else:
        # Return list of 5 identical "no definition found" messages
        no_def_msg = f"No definition found for the word '{
            word.replace('*', 'qu')}'"
        return [no_def_msg] * 5


async def fetch_definition(word):
    return await asyncio.to_thread(_fetch_definition, word)


async def create_dictionary(words, cached=None):
    """
    Create a dictionary of word definitions.

    Args:
        words (list): List of words to fetch definitions for.

    Returns:
        dict: Dictionary with words as keys and their definitions as values.
    """
    # Snapshot before yielding: a new game must not mutate this worker's inputs.
    word_names = tuple(dict.fromkeys(word[0] for word in words))
    existing = dict(cached or {})

    def build():
        return {word: existing[word] if word in existing else _fetch_definition(word)
                for word in word_names}

    return await asyncio.to_thread(build)


def has_definition(word: str, wordnet_path: str) -> bool:
    """Check if a word has any definition in WordNet. O(1) via pre-built index."""
    return word in _get_wordnet_index(wordnet_path)


class TrieNode:
    """
    A node in the Trie data structure.

    Attributes:
        children (dict): A dictionary mapping characters to child TrieNodes.
        end_of_word (bool): A flag indicating if the node represents the end of a word.
    """

    def __init__(self):
        """
        Initialize a TrieNode.
        """
        self.children = {}  # Initialize an empty dictionary for child nodes
        self.end_of_word = (
            False  # Initially, this node does not represent the end of a word
        )


class Trie:
    """
    A Trie data structure for efficient word storage and retrieval.

    Attributes:
        root (TrieNode): The root node of the Trie.
    """

    def __init__(self):
        """
        Initialize a Trie.
        """
        self.root = TrieNode()  # Create the root node of the Trie

    def insert(self, word):
        """
        Insert a word into the Trie.

        Args:
            word (str): The word to insert.
        """
        node = self.root  # Start from the root node
        for char in word:
            # If the character is not already a child of the current node, add it
            if char not in node.children:
                # Create a new node for the character
                node.children[char] = TrieNode()
            node = node.children[
                char
            ]  # Move to the child node corresponding to the character
        node.end_of_word = True  # Mark the end of the word at the last character node


class WordiculumGame:
    """
    The main game logic.

    Attributes:
        full_dict (set): A set of words loaded from a file. Word has to be in this list to be valid.
        grid (list): The 4x4 grid of letters.
        grid2 (list): A modified grid with '*' replaced by 'q'.
        all_words (set): A set of all possible words found in the grid.
        found_words (set): A set of words found by the player.
        total_score (int): The total score of the player.
        state (bool): The state of the game (True if active, False if ended).
    """

    class Words:
        def __init__(self):
            self.all_words = set()  # Set of all possible words in the grid
            self.found_words = set()  # Set of words found by the player
            # Set of grid positions that are no longer part of any possible remaining words
            self.dead_letter_set = set()
            self.dead_positions = set()  # Set of positions that are dead letters
            self.remaining_words = set()  # Set of words that are yet to be found
            self.position_counts = {}  # Cached count of remaining uses per position
            self.current_word = ""  # The current word being formed by the player
            self.wordcomplete = False  # Flag to indicate if the current word is complete
            self.big_word_threshold = 0  # Threshold for big words
            self.large_word_count = 0  # Count of large words
            self.position_counts = {}  # Dictionary to count the usage of each position
            self.letter_usage = {}  # Dictionary to track the usage of each letter
            # Maximum number of times any tile position is used across all possible words
            self.max_tile_uses = 1

    class Settings:
        def __init__(self):
            self.word_length_min = 2  # Minimum word length
            self.test_grid = False  # Flag to indicate if a test grid is being used
            self.restore_method = 0  # Restore method: 0 = auto, 1 = broken and not used, 2 = manual
            self.playstyle = 0  # Playstyle: 0 = normal, 1 = blitz, 2 = rush
            self.do_animations = True  # Flag to enable/disable animations
            self.hinting = False  # Flag to enable/disable hinting
            self.hintinglevel = 0  # Level of hinting
            self.is_long_press = False  # Flag to indicate if a long press is detected
            self.plurals = False  # Flag to enable/disable finding plurals
            self.longest = False  # Flag to enable/disable revealing the length of the longest word
            self.dead_reveal = False  # Flag to enable/disable revealing dead letters
            self.test_grid_version = 0  # Version of the test grid
            self.remove_undefined = True  # Flag to enable/disable removing undefined words
            self.star_size_divisor = 12  # Divisor to determine star size
            self.searchlight_divisor = 0  # Divisor to determine searchlight size
            self.show_dice_nums = True  # Flag to enable/disable showing dice numbers
            self.show_alt_paths = True  # Flag to enable/disable showing alternate paths
            self.show_score_bubbles = True  # Flag to enable/disable showing score bubbles
            self.show_total_scores = False  # high score or total score for leaderboard

    class Scores:
        def __init__(self):
            self.total_score = 0  # Total score of the player
            self.highscoreval = 0  # High score value
            self.temphighscore = 0  # Temporary high score value

    class Grid:
        def __init__(self):
            self.grid: list[list[str]] | None = None  # The 4x4 grid of letters
            self.grid2: list[list[str | None]] | None = None  # A modified grid with '*' replaced by 'q'
            self.dice_grid: list[list[int]] | None = None  # The grid of dice numbers
            self.selected_positions: list[tuple[int, int]] = []  # List of selected positions
            self.altpos: list[list[tuple[int, int]]] = []  # List of alternative positions
            self.true_page_width: int = 0  # True width of the page
            self.true_page_height: int = 0  # True height of the page
            self.letter_tile_dims: list[float] = []  # Dimensions of the letter tiles

    def __init__(self):
        self.full_dict = self.load_wordlist(
            str(ASSETS_DIR / "wordlist.txt"))  # Load the wordlist from a file
        self._trie = self._build_trie(self.full_dict)

        self.gridstates = self.Grid()  # Initialize the grid states

        # Generate the initial 4x4 grid of letters
        self.gridstates.grid = [["" for _ in range(4)] for _ in range(4)]

        # Initialize grid2 as a 4x4 grid filled with None placeholders
        self.gridstates.grid2 = [["" for _ in range(4)] for _ in range(4)]

        # Check if the original grid contains any '*' characters (which represent 'Qu')
        if any("*" in sublist for sublist in self.gridstates.grid):
            # Create grid2 with '*' replaced by 'q' to handle 'Qu' properly
            self.gridstates.grid2 = self.create_q_grid(self.gridstates.grid)

        self.words = self.Words()  # Initialize the words
        self.settings = self.Settings()  # Initialize the settings
        self.scores = self.Scores()  # Initialize the scores
        self.state = False  # Initialize the game state as inactive
        self.rush_timer: object | None = None  # Initialize the rush timer
        self.rush_timer2: object | None = None  # Initialize the landscape rush timer
        self.dictionary_task: asyncio.Task | None = None  # Initialize the dictionary task
        self.dic = {}  # Initialize the dictionary

        # Initialize the game by finding all valid words on the grid
        self.initialize_game()

    async def remove_undefined_words(self):
        """
        Removes words from all_words that don't have dictionary definitions.
        Only runs if self.settings.remove_undefined is True.
        """

        if not self.settings.remove_undefined or not self.words.all_words:
            return
        words_to_remove = set()

        # Create dictionary of definitions if not already created

        # need to wait until self.words.all_wordsis not empty before doing the rest of this function

        self.dictionary_task = asyncio.create_task(
            create_dictionary(self.words.all_words))

        self.dic = await self.dictionary_task

        # self.dic = await create_dictionary([word[0] for word in self.words.all_words])

        # Check each word in all_words
        valcount = 0
        for word_tuple in self.words.all_words:
            word = word_tuple[0]
            if word in self.dic:
                # Check if all definitions are "No definition found"
                definitions = self.dic[word]
                if all(def_text.startswith("No definition found") for def_text in definitions):
                    words_to_remove.add(word_tuple)
                    valcount += len(word)
        # Remove words without definitions
        if len(words_to_remove) > 0:
            self.words.all_words -= words_to_remove
            return len(words_to_remove), valcount

    def create_q_grid(self, grid):
        """
        Create a modified version of the grid with '*' replaced by 'q'.

        Args:
            grid (list): The original grid.

        Returns:
            list: A modified grid with '*' replaced by 'q'.
        """
        return [[cell.replace("*", "q") for cell in row] for row in grid]

    def load_wordlist(self, filename):
        """
        Load a wordlist from a file.

        Args:
            filename (str): The path to the wordlist file.

        Returns:
            set: A set of words from the file.
        """

        # Check if the wordlist file exists at the given path
        if os.path.exists(filename):
            # Open and read the file
            with open(filename, "r") as file:
                # Split the file's contents into lines and store them as a set
                return set(file.read().splitlines())
        # Return an empty set if the file does not exist
        return set()

    def generate_new_grid(self):
        """
        Generates a new 4x4 game grid.

        Args:
            testing (bool): If True, returns a fixed grid for testing purposes.
                            If False, generates a random grid using the dice.

        Returns:
            list: A 4x4 grid of letters (list of lists).
        """

        # test grid or random grid?
        testing = self.settings.test_grid
        test_grid1 = [
            ["e", "h", "i", "g"],
            ["o", "c", "i", "v"],
            ["k", "i", "r", "*"],
            ["s", "o", "u", "w"],
        ], [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16]]
        test_grid2 = [
            ["t", "l", "g", "n"],
            ["a", "e", "i", "a"],
            ["s", "t", "r", "s"],
            ["d", "e", "h", "b"],
        ], [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16]]
        test_grid3 = [
            ["w", "k", "t", "m"],
            ["s", "d", "t", "c"],
            ["v", "m", "r", "n"],
            ["d", "t", "f", "q"],
        ], [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16]]
        test_grid4 = [
            ["t", "a", "o", "c"],
            ["l", "i", "s", "m"],
            ["u", "n", "b", "i"],
            ["b", "o", "g", "d"],
        ], [[1, 2, 3, 4], [5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16]]

        # Define the 16 dice, each with six possible letters and an original index
        dice = [
            ("AAEEGN", 1),  # Dice 1
            ("ELRTTY", 2),  # Dice 2
            ("AOOTTW", 3),  # Dice 3
            ("ABBJOO", 4),  # Dice 4
            ("EHRTVW", 5),  # Dice 5
            ("CIMOTU", 6),  # Dice 6
            ("DISTTY", 7),  # Dice 7
            ("EIOSST", 8),  # Dice 8
            ("DELRVY", 9),  # Dice 9
            ("ACHOPS", 10),  # Dice 10
            ("HIMNQU", 11),  # Dice 11
            ("EEINSU", 12),  # Dice 12
            ("EEGHNW", 13),  # Dice 13
            ("AFFKPS", 14),  # Dice 14
            ("HLNNRZ", 15),  # Dice 15
            ("DEILRX", 16),  # Dice 16
        ]

        # Shuffle the dice (this shuffles both the string and the index together)
        random.shuffle(dice)

        # Roll each die and arrange them in a 4x4 grid
        # Initialize empty lists to store the letters and their corresponding die numbers
        letter_grid = []
        dice_number_grid = []

        # Iterate over each row of the 4x4 grid
        for i in range(4):
            row_letters = []
            row_dice_numbers = []
            for j in range(4):
                # Get the shuffled die and its original index for the current position
                die_faces, die_index = dice[
                    i * 4 + j
                ]  # Get the shuffled die and its original index
                # Randomly select a letter from the die's faces and handle 'Qu' by replacing 'q' with '*'
                rolled_letter = (
                    random.choice(die_faces).lower().replace("q", "*")
                )  # Roll the die
                row_letters.append(rolled_letter)
                # Store the original die index (for reference if needed)
                # Use the original die index
                row_dice_numbers.append(die_index)
            # Add the row of letters to the letter grid
            letter_grid.append(row_letters)
            # Add the row of die numbers to the dice number grid
            dice_number_grid.append(row_dice_numbers)

        # If testing mode is enabled, return a fixed grid for consistency in tests
        if testing:
            if self.settings.test_grid_version == 0:
                test_grid_val = test_grid1
            elif self.settings.test_grid_version == 1:
                test_grid_val = test_grid2
            elif self.settings.test_grid_version == 2:
                test_grid_val = test_grid3
            elif self.settings.test_grid_version == 3:
                test_grid_val = test_grid4

            return test_grid_val
        else:
            # Return the randomly generated letter grid
            return letter_grid, dice_number_grid

    def initialize_game(self, is_restore=False):
        """
        Initialize the game by finding all possible words in the grid.
        """

        # Populate all_words by finding all valid words on the grid, ignoring the visited matrix
        all_words, _ = self.find_all_words(
            self.gridstates.grid, self.full_dict)

        # Filter duplicates, keeping only one copy of each word unless it contains 'q', 'qu', or '*'
        all_words_filtered = self.filter_duplicates(all_words)

        self.words.all_words = {word for word in all_words_filtered if len(
            word[0]) >= self.settings.word_length_min}

        if not is_restore:
            self.words.remaining_words = self.words.all_words.copy()
            for i in range(4):
                for j in range(4):
                    self.words.letter_usage[(i, j)] = 0
        else:
            # Restore newly eligible words without replacing saved paths or usage counts.
            saved_names = {word for word, _ in self.words.remaining_words | self.words.found_words}
            self.words.remaining_words.update(pair for pair in self.words.all_words
                                              if pair[0] not in saved_names)

        self.max_tile_uses = self.calculate_max_tile_uses()
        self.rebuild_position_counts()

    async def post_initialize(self):
        """
        Perform post-initialization tasks that depend on all_words being populated.
        Must be called after initialize_game.
        """
        # Remove words with no dictionary definitions
        valz = await self.remove_undefined_words()

        if valz:
            removed_len = valz[0]  # Number of words removed
            val_of = valz[1]  # Total value of removed words

        if valz:
            return removed_len, val_of
        else:
            return (None, None)  # Return None if no words were removed

    async def dead_find(self):
        self.words.dead_letter_set = self.find_dead_letters()

    def filter_duplicates(self, all_words):
        """
        Filter duplicate words, keeping only one copy unless the word contains 'q', 'qu', or '*'.

        Args:
        all_words (set): A set of tuples (word, path) representing all found words and their paths.

        Returns:
        set: A filtered set of tuples (word, path) with duplicates removed as per the rules.
        """
        word_map = {}  # Dictionary to store words and their paths

        for word, path in all_words:
            if word not in word_map:
                # If the word is not in the map, add it with its path
                word_map[word] = [path]
            else:
                # If the word is already in the map, check if it should be kept
                if "q" in word or "*" in word or "qu" in word:
                    # For words containing 'q', 'qu', or '*', check if the path differs on those tiles
                    if not self.is_duplicate_path(word_map[word], path):
                        word_map[word].append(path)
                else:
                    # For other words, ignore duplicates
                    continue

        # Flatten the word_map into a set of (word, path) tuples
        filtered_words = set()
        for word, paths in word_map.items():
            for path in paths:
                filtered_words.add((word, path))

        return filtered_words

    def is_duplicate_path(self, existing_paths, new_path):
        """
        Check if a new path is a duplicate of existing paths for words containing 'q', 'qu', or '*'.

        Args:
        existing_paths (list): A list of existing paths for the word.
        new_path (tuple): The new path to check.

        Returns:
        bool: True if the new path is a duplicate, False otherwise.
        """
        for path in existing_paths:
            # Compare the new path with each existing path
            if self.paths_differ_on_q_tiles(path, new_path):
                return False  # Paths differ on 'q', 'qu', or '*' tiles, so it's not a duplicate
        return True  # All paths are duplicates

    def paths_differ_on_q_tiles(self, path1, path2):
        """
        Check if two paths differ on tiles containing 'q', 'qu', or '*'.

        Args:
        path1 (tuple): The first path to compare.
        path2 (tuple): The second path to compare.

        Returns:
        bool: True if the paths differ on 'q', 'qu', or '*' tiles, False otherwise.
        """
        for (i1, j1), (i2, j2) in zip(path1, path2):
            # Check if the tiles at the current positions are 'q', 'qu', or '*'
            tile1 = self.gridstates.grid[i1][j1]
            tile2 = self.gridstates.grid[i2][j2]
            if tile1 in ["q", "*"] or tile2 in ["q", "*"]:
                if (i1, j1) != (i2, j2):
                    return True  # Paths differ on a 'q', 'qu', or '*' tile
        return False  # Paths do not differ on 'q', 'qu', or '*' tiles

    def is_valid(self, i, j, visited):
        """
        Check if a grid position is valid and not visited.

        Args:
            i (int): Row index.
            j (int): Column index.
            visited (list): 2D list of visited positions.

        Returns:
            bool: True if valid, False otherwise.
        """

        # Check if the indices are within the 4x4 grid and the position has not been visited
        return 0 <= i < 4 and 0 <= j < 4 and not visited[i][j]

    def find_words_util(
        self, grid, visited, trie_node, i, j, path, all_words, word_to_find=None
    ):
        """
        Utility function to find words in the grid using backtracking.

        Args:
            grid (list): The grid of letters.
            visited (list): 2D list of visited positions.
            trie_node (TrieNode): Current Trie node.
            i (int): Row index.
            j (int): Column index.
            path (list): Current path of positions.
            all_words (set): Set of all found words.
            word_to_find (str): Word to find (optional).

        Returns:
            bool: True if the word is found, False otherwise.
        """

        # Check if the current position is valid and the letter exists in the Trie node's children
        if not self.is_valid(i, j, visited) or grid[i][j] not in trie_node.children:
            return False

        # Get the current character from the grid
        char = grid[i][j]
        # Mark the current position as visited
        visited[i][j] = True
        # Add the current position to the path
        path.append((i, j))

        # Move to the child node corresponding to the current character in the Trie
        trie_node = trie_node.children[char]

        # If the current Trie node marks the end of a word, reconstruct the word from the path
        if trie_node.end_of_word:
            word = "".join(
                grid[x][y] for x, y in path
            )  # Reconstruct the word from the path
            # If the word hasn't been added to all_words yet, add it along with its path
            if word not in all_words:
                # Store the word and its path
                all_words.add((word, tuple(path)))
            # If we are searching for a specific word and it's found, return True
            if word == word_to_find:
                return True

        # Define all possible directions (including diagonals) to move in the gri
        for dx, dy in [
            (-1, -1),
            (-1, 0),
            (-1, 1),
            (0, -1),
            (0, 1),
            (1, -1),
            (1, 0),
            (1, 1),
        ]:

            # Recursively search neighboring positions
            if self.find_words_util(
                grid, visited, trie_node, i + dx, j + dy, path, all_words, word_to_find
            ):
                return True

        # Backtrack: remove the current position from the path and mark it as not visited
        path.pop()  # Backtrack
        visited[i][j] = False
        return False

    def _build_trie(self, wordlist):
        """Build a Trie from the given wordlist."""
        trie = Trie()
        for word in wordlist:
            trie.insert(word)
        return trie

    def find_all_words(self, grid, wordlist_dict, word_to_find=None):
        """
        Find all possible words in the grid.

        Args:
            grid (list): The grid of letters.
            wordlist_dict (set): the set of valid words.
            word_to_find (str): Word to find (optional).

        Returns:
            set: Set of all found words.
        """

        # Use the modified grid that handles 'Qu' if applicable
        q_grid = self.gridstates.grid2  # Use the second grid with '*' replaced by 'Q'

        # Use cached Trie
        trie = self._trie

        # Initialize a 4x4 matrix to keep track of visited positions during the search
        visited = [[False for _ in range(4)] for _ in range(4)]
        # Initialize an empty set to store all found words and their paths
        all_words = set()

        def search_grid(current_grid):
            """
            Search the grid for words using the Trie.

            Args:
                current_grid (list): The current grid to search.

            Returns:
                bool: True if the word is found, False otherwise.
            """
            for i in range(4):
                for j in range(4):
                    # Start searching from each position in the grid
                    if self.find_words_util(
                        current_grid,
                        visited,
                        trie.root,
                        i,
                        j,
                        [],
                        all_words,
                        word_to_find,
                    ):
                        return True  # Stop searching if the word is found

        # First, search the original grid
        if search_grid(grid):  # Search the original grid
            return all_words, visited
        # If not found, search the modified grid that handles 'Qu'
        if search_grid(q_grid):  # Search the modified grid
            return all_words, visited
        # Return all found words and the visited matrix
        return all_words, visited

    def find_dead_letters(self):
        """Find grid positions that are no longer part of any possible remaining words."""
        try:
            # Use the maintained remaining_words set instead of recalculating
            active_positions = set()
            for word, path in self.words.remaining_words:
                active_positions.update(path)

            dead_letters = set()
            for i in range(4):
                for j in range(4):
                    # Check if the position is not in active positions
                    if (i, j) not in active_positions:
                        # Get the letter at the position
                        letter = self.gridstates.grid[i][j]
                        # Get the dice number at the position
                        dice_number = self.gridstates.dice_grid[i][j]
                        # Add the position, letter, and dice number to dead_letters set
                        dead_letters.add((i, j, letter, dice_number))

            return dead_letters  # Return the set of dead letters
        except (IndexError, TypeError, AttributeError):
            return set()  # Return an empty set in case of an exception

    def rebuild_position_counts(self):
        """Rebuild position_counts cache from remaining_words."""
        counts = {}
        for i in range(4):
            for j in range(4):
                counts[(i, j)] = 0
        for _, path in self.words.remaining_words:
            for pos in path:
                counts[pos] = counts.get(pos, 0) + 1
        self.words.position_counts = counts

    def count_remaining_uses(self):
        """Return cached position counts (rebuild if missing)."""
        if not hasattr(self.words, 'position_counts') or not self.words.position_counts:
            self.rebuild_position_counts()
        return self.words.position_counts

    def update_remaining_words(self, found_word_tuple):
        """Update remaining_words when a word is found and decrement position counts."""
        word, path = found_word_tuple
        to_remove = None
        for remaining_word, remaining_path in self.words.remaining_words:
            if word == remaining_word:
                to_remove = (remaining_word, remaining_path)
                break
        if to_remove:
            self.words.remaining_words.remove(to_remove)
            for pos in to_remove[1]:
                if pos in self.words.position_counts:
                    self.words.position_counts[pos] -= 1

    def reset_game_values(self):
        """Reset game-specific values before starting a new game"""
        # Clear all words found in the grid
        self.words.all_words = set()
        # Clear all words found by the player
        self.words.found_words = set()
        # Clear the set of dead letter positions
        self.words.dead_letter_set = set()
        # Clear the set of dead positions
        self.words.dead_positions = set()
        # Clear the set of remaining words to be found
        self.words.remaining_words = set()
        # Reset position counts cache
        self.words.position_counts = {}
        # Clear the dictionary tracking letter usage
        self.words.letter_usage = {}
        # Reset the maximum tile usage count
        self.words.max_tile_uses = 1
        # Clear the dictionary cache
        self.dic = {}

    def update_letter_usage(self, path):
        """Update usage count for each position in the found word's path"""
        for pos in path:
            self.words.letter_usage[pos] += 1

    def calculate_max_tile_uses(self):
        """Calculate the maximum number of times any tile position is used across all possible words"""
        total_uses = {}

        # Initialize counts for all positions
        for i in range(4):
            for j in range(4):
                total_uses[(i, j)] = 0

        # Count uses in ALL words
        for _, path in self.words.all_words:
            for pos in path:
                total_uses[pos] = total_uses.get(pos, 0) + 1

        # Find the maximum uses
        max_uses = max(total_uses.values()) if total_uses else 1

        return max_uses

    # end of game class
