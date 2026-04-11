# Wordiculum — Steam Deck / Arcade Cabinet

**Experiment with Words** — a free word discovery puzzle game.

> This branch is the fixed-layout build for a Steam Deck running as an arcade cabinet, output to a 1920×1080 external monitor via Proton Experimental. Layout is hardcoded to that resolution. For the responsive desktop build see the `main` branch, for the Google Play release see the `android` branch.

[wordiculum.com](https://www.wordiculum.com)

---

## The Game

Find words by connecting adjacent letters in a 4×4 grid — including diagonals. No ads, no tracking, no in-game purchases, no nagging, no enshittification.

## Game Modes

- **Classic** — relaxed, no time limit, word definitions included
- **Blitz** — 180-second challenge
- **Rush** — start with 25 seconds, each word adds more time
- **Maze** — navigate a 12×6 letter grid from start to exit, spelling words as you go

## Features

- Fixed 1920×1080 layout optimised for TV/arcade display
- Controller/gamepad support via Steam Input (F-keys + arrows + Enter/Escape)
- Score bubbles, alternative path highlighting, dead letter ghosting
- Medal and ranking system with title progression
- Global leaderboard (opt-in)
- Hint system in Classic mode after 77% completion
- Light/Dark theme, adjustable animations and display options

## Setup

Add as a non-Steam game in Steam, configure Steam Input to map controller buttons to keyboard inputs. Run via Proton Experimental on Steam Deck.

## Tech

Built with [Flet](https://flet.dev) (Python → Flutter). WordNet for definitions, SCOWL for the word list, pygame for audio.

## Building

```
flet build windows
```

Requires the Flet build toolchain and Flutter SDK installed.

## Credits

Developed by Gordon Smith / Gubbins Inc.
