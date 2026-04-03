## Curated Response To The Proposed Maze Mode

This response reflects the current Wordiculum codebase, the approved maze spec, and the clarifications from the follow-up discussion.

## Overall judgement

The proposed game mode is mechanically sound and should fit Wordiculum well if it is implemented as an isolated parallel mode, exactly as the spec intends. The core idea is clear:

- the player stands on a tile
- each submitted word is one move
- the player lands on the final tile of that word-path
- the objective is to reach the exit in the fewest turns

That is a good fit for the existing game because Wordiculum already has:

- dictionary-backed word validation
- trie-based path search
- adjacency/path logic
- controller and keyboard support
- pagelet / overlay UI patterns

The main implementation risk is not the game concept. It is startup performance while generating a maze and calculating par on a much larger board than the existing 4x4 grid.

## Important clarification: what "shortest path" means here

Shortest path does not mean "find one word from start to end".

It means:

- state = current tile
- one move = one submitted valid word beginning at the current tile
- result of the move = player relocates to the path's last tile
- shortest path = the minimum number of submitted words needed to reach the exit tile

So the solver is not trying to find one magical winning word. It is trying to find the shortest sequence of word-moves.

Example:

1. Start tile -> word A -> tile X
2. Tile X -> word B -> tile Y
3. Tile Y -> word C -> exit tile

That is a 3-turn solution.

## Recommendation: keep trie-based prefix pruning

This is the single most important algorithmic recommendation.

The trie should still be used during DFS move generation. This is not a gameplay restriction. It does not reject valid words or remove valid player moves. It is just the standard way to avoid exploring partial letter paths that cannot possibly become words.

The distinction is:

- `full_dict` tells you whether a complete spelled string is a valid word
- the trie tells you whether the current partial prefix is worth continuing

Without trie prefix checking, a 12x6 board becomes too expensive because you would be exploring enormous numbers of simple paths that never form words.

So the right approach is:

- use trie during DFS to decide whether to continue exploring a partial path
- when a trie node is an end-of-word, record a legal move
- optionally also check `word in full_dict` as the terminal validation

This is still consistent with the intended design principle that all valid word-paths are legal player moves.

## Recommendation: think in terms of move generation plus solver, not one giant route search

The clean mental model is:

- DFS generates all legal one-move options from a tile
- BFS chains those one-move options across multiple turns

So:

- DFS = "what valid words can I play from this tile?"
- BFS = "what is the fewest number of those moves needed to reach the exit?"

This matches the game mechanics exactly.

## Recommendation: exact path identity is probably not solver-important

Your clarification was useful here.

If the game rule is effectively:

- start on tile S
- end on tile E
- if the submitted path spells a valid word and starts at S and ends at E, the move is valid

then the solver usually does not need to care about every exact path variant.

That means it is reasonable to compress or deduplicate internal move data. For solving purposes, the key fact is usually:

- from start tile S, there exists a valid move to end tile E

Optionally keep one representative word/path for display or validation support.

A practical internal representation would be one of:

- `(start_tile, end_tile)`
- `(start_tile, end_tile, word)`

with one representative path stored if needed for UI or debugging.

This helps control graph size without changing the player-facing rules.

## Recommendation: do not search all possible multi-turn routes exhaustively

You do not need to enumerate every possible complete route through the maze.

What you do need is an exact way to generate all valid one-move successors from a tile.

After that, exact shortest-turn solving can still be done with BFS because each move has equal cost: one turn.

So the best implementation shape is:

- state = current tile
- generate legal outgoing moves from that tile
- cache them
- BFS over tile states until exit is reached

This can be done lazily:

- only generate moves for a tile when BFS first expands that tile
- memoize the result

That should be safer than trying to materialize a giant full move graph up front.

## Recommendation: add a maximum path length cap

This should be part of the design.

On a 72-tile board, unrestricted DFS is the real cost center. A hard cap on explored word length is sensible and should improve load time a lot.

The exact cap should be playtested, but the principle is correct.

## Recommendation: keep Maze mode isolated from existing playstyle state unless there is a very strong reason not to

You said you do not care whether this is "idiomatic" as long as it is good engineering.

In this repo, isolation is the safer choice.

The existing code and settings model assume the current classic/blitz/rush structure. For Maze mode, the spec's current approach is good:

- do not route it through `new_game()`
- do not mutate classic game state unnecessarily
- do not rely on the existing `playstyle` value unless there is a concrete implementation gain that outweighs the coupling risk

This is especially important for:

- save / restore
- high score handling
- leaderboard logic
- existing mode-specific UI flows

## Recommendation: keep invalid word = wasted turn

This was explicitly confirmed in discussion and should remain part of the mechanic.

No further recommendation here except that feedback must be extremely clear:

- invalid word
- turn consumed
- path reset to current tile

That should be visible and immediate so the game feels strict rather than confusing.

## Recommendation: continue to avoid invasive changes to the existing 4x4 game

This still stands.

The current codebase is large and concentrated in `src/main.py`. Reusing truly generic helpers is good. Reusing classic-mode UI or state flows too aggressively is likely to create regressions.

So the current direction remains the right one:

- additive changes
- isolated maze pagelet
- separate maze rendering logic
- only generalise helpers where the generalisation is genuinely useful for both modes

## Complexity / algorithm judgement

Finding the shortest turn-count route is not NP-hard in the way originally feared.

Once you define the maze as:

- nodes = current tile positions
- edges = valid one-turn word-moves from one tile to another

then finding the fewest turns from start to exit is a standard shortest-path problem on an unweighted graph. BFS is the natural exact solution.

The expensive part is not BFS.

The expensive part is generating valid outgoing moves from a tile on a large board, because that requires DFS over many adjacent letter paths. That is where trie prefix pruning and a path-length cap matter.

So the main concern is performance, not theoretical intractability.

## Final recommendation

The proposed game mechanics are good and should be kept broadly as designed.

The main adjustments I recommend are:

- keep trie-based prefix pruning during DFS move generation
- think in terms of one-move generation plus BFS over turns
- allow internal deduplication of equivalent moves where exact path identity does not matter
- prefer lazy cached move generation over eagerly building everything if startup time becomes an issue
- add a hard max explored path length
- keep Maze mode isolated from existing classic/blitz/rush state and layout logic

That preserves the intended player experience while making the design more realistic to implement efficiently in the current Wordiculum codebase.
