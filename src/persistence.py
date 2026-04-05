"""
Wordiculum persistence module.

All file I/O, settings management, game state save/load,
encryption/decryption, and wordlist update logic.
"""
import os
import json
import ssl
import threading
from urllib.request import urlopen, Request
from urllib.error import HTTPError, URLError

from config import DEFAULT_SETTINGS, BOOLEAN_SETTINGS_KEYS


def get_persistent_storage_path():
    """
    Get the path to the persistent storage directory.

    Returns:
        str: Path to the persistent storage directory.
    """
    persistent_dir = os.getenv("FLET_APP_STORAGE_DATA", "assets")
    if not os.path.exists(persistent_dir):
        try:
            os.makedirs(persistent_dir)
        except OSError:
            pass
    return persistent_dir


def settings_f_path(settingsfilename, forced=False):
    """
    Return the correct path for the settings file.

    Args:
        settingsfilename (str): Name of the settings file.
        forced (bool): If True, return the persistent path even if it doesn't exist.

    Returns:
        str: Path to the settings file.
    """
    persistent_dir = get_persistent_storage_path()
    settings_file_persistent = os.path.join(persistent_dir, settingsfilename)
    settings_file_assets = os.path.join("assets", settingsfilename)

    if os.path.exists(settings_file_persistent):
        return settings_file_persistent
    elif os.path.exists(settings_file_assets):
        return settings_file_assets
    else:
        return None if not forced else settings_file_persistent


def encrypt_data(data: str, key: int = 42, gridshare=False) -> str:
    """
    Encrypt data using a simple XOR cipher.

    Args:
        data (str): Data to encrypt.
        key (int): Encryption key (default is 42).

    Returns:
        str: Encrypted data with markers.
    """
    if not gridshare:
        at_start = "<<WORDICULUM_BACKUP>>"
        at_end = "<<END_BACKUP>>"
    else:
        at_start = "<<GRIDSHARE>>"
        at_end = "<<ENDGRIDSHARE>>"
    encrypted = ''.join([hex(ord(c) ^ key)[2:].zfill(2) for c in data])
    return f"{at_start}{encrypted}{at_end}"


def decrypt_data(encrypted: str, key: int = 42, gridshare=False) -> str:
    """
    Decrypt data using a simple XOR cipher.

    Args:
        encrypted (str): Encrypted data with markers.
        key (int): Decryption key (default is 42).

    Returns:
        str: Decrypted data.

    Raises:
        ValueError: If the backup format is invalid.
    """
    # Find start and end markers
    if not gridshare:
        start_marker = "<<WORDICULUM_BACKUP>>"
        end_marker = "<<END_BACKUP>>"
    else:
        start_marker = "<<GRIDSHARE>>"
        end_marker = "<<ENDGRIDSHARE>>"

    start_pos = encrypted.find(start_marker)
    if start_pos == -1:
        raise ValueError("Invalid backup format: start marker not found")

    start_pos += len(start_marker)  # Move past the start marker
    end_pos = encrypted.find(end_marker, start_pos)
    if end_pos == -1:
        raise ValueError("Invalid backup format: end marker not found")

    # Extract the encrypted data between markers
    encrypted_data = encrypted[start_pos:end_pos]

    # Decrypt
    decrypted = ''
    for i in range(0, len(encrypted_data), 2):
        hex_pair = encrypted_data[i:i+2]
        char_code = int(hex_pair, 16) ^ key
        decrypted += chr(char_code)
    return decrypted


def _migrate_string_bools(settings):
    """Convert legacy string booleans ("true"/"false") to real booleans."""
    migrated = False
    for key in BOOLEAN_SETTINGS_KEYS:
        if key in settings and isinstance(settings[key], str):
            settings[key] = settings[key].lower() == "true"
            migrated = True
    return migrated


def load_settings(filename=None):
    """Load settings with robust error handling and recovery"""
    if filename is None:
        persistent_dir = get_persistent_storage_path()
        settings_file_persistent = os.path.join(
            persistent_dir, "settings.json")
        settings_file_assets = os.path.join("assets", "settings.json")
        backup_file = os.path.join(persistent_dir, "settings.json.bak")
    else:
        settings_file_persistent = filename
        settings_file_assets = os.path.join(
            "assets", os.path.basename(filename))
        backup_file = f"{filename}.bak"

    def _merge_defaults(s: dict) -> dict:
        """Fill in any keys added to DEFAULT_SETTINGS since this settings file was written."""
        for key, default in DEFAULT_SETTINGS.items():
            s.setdefault(key, default)
        return s

    # Try loading from persistent storage
    user_settings = {}
    if os.path.exists(settings_file_persistent):
        try:
            with open(settings_file_persistent, "r") as file:
                user_settings = json.load(file)
                _migrate_string_bools(user_settings)
                _merge_defaults(user_settings)
                save_settings(user_settings, settings_file_persistent)
                return user_settings
        except (json.JSONDecodeError, IOError) as e:
            # Try loading from backup
            if os.path.exists(backup_file):
                try:
                    with open(backup_file, "r") as file:
                        user_settings = json.load(file)
                        _migrate_string_bools(user_settings)
                        _merge_defaults(user_settings)
                        save_settings(user_settings, settings_file_persistent)
                        return user_settings
                except (json.JSONDecodeError, IOError) as e:
                    pass

    # If persistent storage failed, try assets
    if os.path.exists(settings_file_assets):
        try:
            with open(settings_file_assets, "r") as file:
                user_settings = json.load(file)
                _migrate_string_bools(user_settings)
                _merge_defaults(user_settings)
                save_settings(user_settings, settings_file_persistent)
                return user_settings
        except (json.JSONDecodeError, IOError) as e:
            pass

    # If all else fails, create new settings file with defaults and return defaults
    os.makedirs(os.path.dirname(settings_file_persistent), exist_ok=True)
    save_settings(DEFAULT_SETTINGS, settings_file_persistent)
    return DEFAULT_SETTINGS.copy()


def save_settings(settings, filename=None):
    """Save settings with robust error handling and backup creation"""
    if filename is None:
        filename = os.path.join(get_persistent_storage_path(), "settings.json")

    backup_file = f"{filename}.bak"
    temp_file = f"{filename}.tmp"

    # Create directory if it doesn't exist
    os.makedirs(os.path.dirname(filename), exist_ok=True)

    # Create backup of existing file if it exists
    if os.path.exists(filename):
        try:
            with open(filename, 'r') as src:
                with open(backup_file, 'w') as dst:
                    dst.write(src.read())
        except IOError as e:
            pass

    # Save to a temporary file first
    try:
        with open(temp_file, 'w') as file:
            json.dump(settings, file, indent=4)
            file.flush()
            os.fsync(file.fileno())  # Ensure data is written to disk

        # Then rename the temp file to the actual file (atomic operation)
        os.replace(temp_file, filename)
        return True
    except IOError as e:
        # If saving to temp file failed, try direct write as last resort
        try:
            with open(filename, 'w') as file:
                json.dump(settings, file, indent=4)
            return True
        except IOError as e:
            return False


_save_timer = None
_save_lock = threading.Lock()


def debounced_save_settings(settings, filename=None, delay=0.5):
    """Save settings after a delay, canceling any pending save.

    Use this for rapid-fire changes (switch toggles, slider drags) to avoid
    hammering the disk with os.fsync() on every interaction.
    """
    global _save_timer
    with _save_lock:
        if _save_timer is not None:
            _save_timer.cancel()
        _save_timer = threading.Timer(delay, save_settings, args=(settings,), kwargs={'filename': filename})
        _save_timer.daemon = True
        _save_timer.start()


def serialize_word_paths(word_path_set):
    """Convert a set of (word, path_tuple) pairs to a JSON-serializable list."""
    return [[word, list(path)] for word, path in word_path_set]


def deserialize_word_paths(word_data_list):
    """Convert a list of [word, path_list] pairs back to a set of (word, path_tuple) pairs."""
    result = []
    for word_data in word_data_list:
        word = word_data[0]
        path = tuple(tuple(pos) for pos in word_data[1])
        result.append((word, path))
    return set(result)


def serialize_letter_usage(letter_usage):
    """Convert {(i,j): count} dict to JSON-serializable {"i,j": count} dict."""
    return {f"{pos[0]},{pos[1]}": count for pos, count in letter_usage.items()}


def deserialize_letter_usage(letter_usage_data):
    """Convert {"i,j": count} dict back to {(i,j): count} dict."""
    result = {}
    for pos_str, count in letter_usage_data.items():
        i, j = map(int, pos_str.split(','))
        result[(i, j)] = count
    return result


def save_game_state(game, reset=False, filename="game_state.json", filename2="share_state.json"):
    """
    Save the current game state to persistent storage.
    """
    persistent_dir = get_persistent_storage_path()
    persistent_path = os.path.join(persistent_dir, filename)
    assets_path = os.path.join("assets", filename)
    backup_path = f"{persistent_path}.bak"
    temp_path = f"{persistent_path}.tmp"

    remaining_words_list = serialize_word_paths(game.words.remaining_words)
    letter_usage_serializable = serialize_letter_usage(game.words.letter_usage)

    if not reset:
        # Prepare the game state dictionary
        share_state = False
        game_state = {
            "grid": game.gridstates.grid,
            "grid2": game.gridstates.grid2,
            "found_words": list(game.words.found_words),
            "remaining_words": remaining_words_list,
            "total_score": game.scores.total_score,
            "word_length_min": game.settings.word_length_min,
            "test_grid": game.settings.test_grid,
            "selected_positions": game.gridstates.selected_positions,
            "current_word": game.words.current_word,
            "wordcomplete": game.words.wordcomplete,
            "dice_grid": game.gridstates.dice_grid,
            'letter_usage': letter_usage_serializable
        }
    else:
        # Prepare the share state dictionary
        share_state = {
            "grid": game.gridstates.grid,
            "grid2": game.gridstates.grid2,
            "found_words": list(game.words.found_words),
            "total_score": game.scores.total_score,
            "word_length_min": game.settings.word_length_min,
            "test_grid": game.settings.test_grid,
            "selected_positions": game.gridstates.selected_positions,
            "current_word": game.words.current_word,
            "wordcomplete": game.words.wordcomplete,
            "dice_grid": game.gridstates.dice_grid,
        }
        # Prepare the reset game state dictionary
        game_state = {
            "grid": None,
            "grid2": None,
            "found_words": None,
            "remaining_words": None,
            "total_score": None,
            "word_length_min": None,
            "test_grid": None,
            "selected_positions": None,
            "current_word": None,
            "wordcomplete": None,
            "dice_grid": None,
            'letter_usage': None
        }

# Create backup of existing file if it exists
    if os.path.exists(persistent_path):
        try:
            with open(persistent_path, 'r') as src:
                with open(backup_path, 'w') as dst:
                    dst.write(src.read())
        except IOError as e:
            pass

    # Save to persistent storage using atomic write
    try:
        # First write to a temporary file
        with open(temp_path, "w") as file:
            json.dump(game_state, file, indent=4)
            file.flush()
            os.fsync(file.fileno())  # Ensure data is written to disk

        # Then rename the temp file to the actual file (atomic operation)
        os.replace(temp_path, persistent_path)

        # Also save to assets for sharing functionality
        with open(assets_path, "w") as file:
            json.dump(game_state, file, indent=4)

        if share_state:
            # Save the share state to a separate file
            share_path = os.path.join(persistent_dir, filename2)
            share_temp_path = f"{share_path}.tmp"

            with open(share_temp_path, "w") as file:
                json.dump(share_state, file, indent=4)
                file.flush()
                os.fsync(file.fileno())

            os.replace(share_temp_path, share_path)

        return True
    except IOError as e:
        # Try direct write as fallback
        try:
            with open(persistent_path, "w") as file:
                json.dump(game_state, file, indent=4)
            return True
        except IOError as e:
            return False


def load_game_state(filename="game_state.json"):
    """
    Load the game state from persistent storage or assets directory.
    """
    persistent_dir = get_persistent_storage_path()
    persistent_path = os.path.join(persistent_dir, filename)
    assets_path = os.path.join("assets", filename)

    # Try persistent storage first
    try:
        if os.path.exists(persistent_path):
            with open(persistent_path, "r") as file:
                game_state = json.load(file)
                # Check if this is a null state (ended game)
                if game_state["grid"] is None:
                    return None

                game_state["found_words"] = deserialize_word_paths(game_state["found_words"])
                if "remaining_words" in game_state:
                    game_state["remaining_words"] = deserialize_word_paths(game_state["remaining_words"])
                if 'letter_usage' in game_state:
                    game_state['letter_usage'] = deserialize_letter_usage(game_state['letter_usage'])
                return game_state
    except (IOError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        pass

    # Fall back to assets if no persistent file exists
    try:
        if os.path.exists(assets_path):
            with open(assets_path, "r") as file:
                game_state = json.load(file)
                # Check if this is a null state (ended game)
                if game_state["grid"] is None:
                    return None

                game_state["found_words"] = deserialize_word_paths(game_state["found_words"])
                if "remaining_words" in game_state:
                    game_state["remaining_words"] = deserialize_word_paths(game_state["remaining_words"])
                if 'letter_usage' in game_state:
                    game_state['letter_usage'] = deserialize_letter_usage(game_state['letter_usage'])
                return game_state
    except (IOError, json.JSONDecodeError, KeyError, TypeError, ValueError):
        pass

    return None


def check_wordlist_update(game):
    """Check if wordlist needs updating and handle the update process"""
    persistent_dir = get_persistent_storage_path()
    metadata_file = os.path.join(persistent_dir, "wordlist_metadata.json")
    assets_metadata = os.path.join("assets", "wordlist_metadata.json")
    wordlist_url = "https://www.wordiculum.com/game_data/wordlist.txt"
    ssl_context = ssl.create_default_context()
    ssl_context.check_hostname = False
    ssl_context.verify_mode = ssl.CERT_NONE

    # Load local metadata
    try:
        # Try persistent storage first
        if os.path.exists(metadata_file):
            with open(metadata_file, "r") as f:
                local_metadata = json.load(f)
        # Fall back to assets
        elif os.path.exists(assets_metadata):
            with open(assets_metadata, "r") as f:
                local_metadata = json.load(f)
        else:
            local_metadata = {"last_modified": None}
    except Exception as e:
        local_metadata = {"last_modified": None}

    # Check server metadata
    try:
        headers = {
            'User-Agent': 'Wordiculum/1.0',
            'Accept': 'text/plain',
            'Connection': 'close'
        }
        req = Request(wordlist_url, method='HEAD', headers=headers)
        with urlopen(req, context=ssl_context, timeout=10) as response:
            server_timestamp = response.headers.get('Last-Modified')

            if not local_metadata["last_modified"] or server_timestamp != local_metadata["last_modified"]:
                # Download updated wordlist
                req = Request(wordlist_url, headers=headers)
                with urlopen(req, timeout=30) as response:
                    content = response.read().decode('utf-8')

                    # Write to temporary file first
                    temp_file = os.path.join(
                        persistent_dir, "wordlist.txt.tmp")
                    with open(temp_file, "w", encoding='utf-8') as f:
                        f.write(content)
                        f.flush()
                        os.fsync(f.fileno())

                    # Move temp file to final location
                    final_file = os.path.join(persistent_dir, "wordlist.txt")
                    os.replace(temp_file, final_file)

                    # Update metadata
                    local_metadata["last_modified"] = server_timestamp

                    # Save metadata to temporary file first
                    temp_metadata = os.path.join(
                        persistent_dir, "wordlist_metadata.json.tmp")
                    with open(temp_metadata, "w") as f:
                        json.dump(local_metadata, f)
                        f.flush()
                        os.fsync(f.fileno())

                    # Move temp metadata to final location
                    os.replace(temp_metadata, metadata_file)

                    # Also update assets copy for sharing/backup
                    try:
                        with open(os.path.join("assets", "wordlist.txt"), "w", encoding='utf-8') as f:
                            f.write(content)
                        with open(assets_metadata, "w") as f:
                            json.dump(local_metadata, f)
                    except Exception as e:
                        pass

                    return True, "Wordlist updated successfully"
            else:
                return False, "Wordlist is up to date"

    except HTTPError as e:
        return False, f"HTTP Error: {e.reason}"
    except URLError as e:
        return False, f"Connection Error: {e.reason}"
    except TimeoutError:
        return False, "Connection timed out"
    except Exception as e:
        try:
            if not os.path.exists(os.path.join(persistent_dir, "wordlist.txt")):
                assets_wordlist = os.path.join("assets", "wordlist.txt")
                if os.path.exists(assets_wordlist):
                    with open(assets_wordlist, "r", encoding='utf-8') as src:
                        with open(os.path.join(persistent_dir, "wordlist.txt"), "w", encoding='utf-8') as dst:
                            dst.write(src.read())
                    return False, "Using bundled wordlist"
        except Exception as backup_error:
            pass
        return False, f"Update check failed: {str(e)}"
