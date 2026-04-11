# Wordiculum — Android (Google Play Release)

**Experiment with Words** — a free word discovery puzzle game.

> This branch is the version published on Google Play. No maze mode. For the current desktop build see the `main` branch.

[wordiculum.com](https://www.wordiculum.com) · [Google Play](https://play.google.com/store/apps/details?id=com.gubbins_inc.wordiculum)

---

## The Game

Find words by connecting adjacent letters in a 4×4 grid — including diagonals. No ads, no tracking, no in-game purchases, no nagging.

## Game Modes

- **Classic** — relaxed, no time limit, word definitions included
- **Blitz** — 180-second challenge
- **Rush** — start with 25 seconds, each word adds more time

## Features

- Score bubbles, alternative path highlighting, dead letter ghosting
- Medal and ranking system with title progression
- Global leaderboard (opt-in)
- Hint system in Classic mode after 77% completion
- Backup/restore via clipboard, grid sharing
- Light/Dark theme, adjustable animations and display options

## Tech

Built with [Flet](https://flet.dev) (Python → Flutter). WordNet for definitions, SCOWL for the word list.

## Building for Android

```
flet build apk
```

or for a Play Store release:

```
flet build aab
```

Requires the Flet build toolchain and Flutter SDK installed.

## Credits

Developed by Gordon Smith / Gubbins Inc.
