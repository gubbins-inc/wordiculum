"""
Wordiculum leaderboard module.

API communication, LeaderboardManager class, and leaderboard
submission functions with zero flet dependencies.
"""
import json
import os
import time
from urllib.request import urlopen, Request
from urllib.parse import urlencode

from config import API_KEY, URL_BASE
from persistence import get_persistent_storage_path, load_settings, save_settings


def api_request(params=None, post_data=None, url=None):
    """
    Unified helper for leaderboard API calls.

    Args:
        params: dict of query parameters (for GET requests)
        post_data: dict to JSON-encode as POST body
        url: override URL (defaults to URL_BASE)

    Returns:
        tuple: (result_dict, error_string) - one is always None
    """
    target_url = url or URL_BASE
    headers = {'X-API-Key': API_KEY, 'Content-Type': 'application/json'}

    try:
        if post_data is not None:
            data = json.dumps(post_data).encode('utf-8')
            request = Request(target_url, data=data, headers=headers, method='POST')
        else:
            if params:
                target_url = f"{target_url}?{urlencode(params)}"
            request = Request(target_url, headers=headers)

        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read())
            return result, None
    except Exception as e:
        return None, str(e)


def get_leaderboard(mode_id, api_key, ranking_type='high_score'):
    return api_request(params={'type': 'leaderboard', 'mode_id': mode_id, 'ranking_type': ranking_type})


class LeaderboardManager:
    def __init__(self):
        self.persistent_dir = get_persistent_storage_path()
        self.settings_file_persistent = os.path.join(
            self.persistent_dir, "settings.json")
        self.settings_file_assets = os.path.join("assets", "settings.json")
        self.settings = self.load_settings()
        self.API_KEY = API_KEY
        self.BASE_URL = URL_BASE
        self._last_submitted_scores = [0, 0, 0]  # Initialize scores tracking

    def load_settings(self):
        """Load settings using the global function"""
        return load_settings(self.settings_file_persistent)

    def save_settings(self):
        """Save settings using the global function"""
        return save_settings(self.settings, self.settings_file_persistent)

    def validate_uuid(self, uuid):
        """Check with server if UUID is unique"""
        result, error = api_request(post_data={
            "type": "register",
            "player_id": uuid,
            "nickname": f"Player_{uuid[-4:]}",
            "opted_in": True
        })
        return result is not None and result.get('status') == 'success'

    def generate_timestamp_uuid(self):
        """Generate a UUID based on current timestamp"""
        timestamp = int(time.time() * 1000)
        # Convert timestamp to hex for shorter string
        return f"player_{timestamp:x}"

    def get_unique_uuid(self):
        """Generate and validate UUID until we get a unique one"""
        max_attempts = 5
        for _ in range(max_attempts):
            uuid = self.generate_timestamp_uuid()
            if self.validate_uuid(uuid):
                return uuid
        return None

    def scrub_player_data(self):
        """Scrub all player data from the leaderboard"""
        if not self.settings.get('uuid'):  # This handles both None and non-existent cases
            return False, "No UUID found"

        result, error = api_request(post_data={
            "type": "scrub",
            "player_id": self.settings['uuid']
        })

        if error:
            return False, f"Error deleting data: {error}"
        if result.get('status') == 'success':
            self.settings['leaderboardoptin'] = False
            self.settings['uuid'] = None
            self.settings['nickname'] = None
            self.save_settings()
            return True, "Data successfully deleted"
        return False, result.get('message', 'Unknown error')


def verify_player(uuid_to_check, expected_nickname=None):
    """
    Verify if a UUID exists and optionally check if it matches an expected nickname.

    Args:
        uuid_to_check (str): The UUID to verify
        expected_nickname (str, optional): The nickname to verify against the UUID

    Returns:
        tuple: (bool, str) - (success, message)
    """
    result, error = api_request(params={'type': 'stats', 'player_id': uuid_to_check})
    if error:
        return False, f"Network error: {error}"

    if result.get('status') != 'success':
        return False, f"API Error: {result.get('message', 'Unknown error')}"

    stats = result.get('stats', [])
    if not stats:
        return False, "UUID not found in database"

    if expected_nickname is not None:
        lb_result, lb_error = api_request(params={'type': 'leaderboard', 'mode_id': '1'})
        if lb_error:
            return False, f"Network error: {lb_error}"

        players = lb_result.get('scores', [])
        player = next(
            (p for p in players if p['player_id'] == uuid_to_check), None)

        if player is None:
            return True, "UUID exists but player not found in leaderboard"

        if player['nickname'] != expected_nickname:
            return False, f"UUID exists but nickname mismatch. Found: {player['nickname']}"

        return True, "UUID and nickname match"

    return True, "UUID exists in database"


def submit_word_to_api(word: str, api_key: str):
    """
    Submit a word to the API for inclusion in the wordlist.

    Args:
        word (str): The word to submit
        api_key (str): API key for authentication

    Returns:
        tuple: (result, error)
    """
    return api_request(post_data={'type': 'submit_word', 'word': word})


def submit_medals_to_leaderboard(manager):
    """
    Submit all medal-worthy scores from settings.json to the leaderboard API.

    Args:
        manager: LeaderboardManager instance

    Returns:
        dict: Status of the submission
    """
    # Check if user is opted in to leaderboard
    if not manager.settings.get('leaderboardoptin'):
        return {"status": "error", "message": "User not opted in to leaderboard"}

    # Check if user has UUID and nickname
    uuid = manager.settings.get('uuid')
    nickname = manager.settings.get('nickname')
    if not uuid or not nickname:
        return {"status": "error", "message": "UUID or nickname not set"}

    medals = manager.settings.get('medals', [])

    result, error = api_request(post_data={
        "type": "medal_sync",
        "player_id": uuid,
        "medals": medals
    })
    if error:
        return {"status": "error", "message": error}
    return result


def submit_score_to_leaderboard(game, manager, force=False):
    """
    Submit all high scores from settings.json to the leaderboard API.
    Only submits scores that have changed since last submission.

    Args:
        game: WordiculumGame instance
        manager: LeaderboardManager instance
        force (bool): If True, submit regardless of word count

    Returns:
        dict: Dictionary with submission results for each mode
    """
    # Check if we should submit based on word count (every 5 words) unless forced
    if not force and len(game.words.found_words) % 15 != 0:
        return False

    # Get current high scores from settings
    high_scores = manager.settings.get('high_score', [0, 0, 0])

    # Check if user is opted in to leaderboard
    if not manager.settings.get('leaderboardoptin'):
        return {"status": "error", "message": "User not opted in to leaderboard"}

    # Check if user has UUID and nickname
    uuid = manager.settings.get('uuid')
    nickname = manager.settings.get('nickname')
    if not uuid or not nickname:
        return {"status": "error", "message": "UUID or nickname not set"}

    results = {}

    # Submit each mode's high score if it has changed
    for idx, score in enumerate(high_scores):
        mode_id = idx + 1  # Convert 0-based index to 1-based mode_id

        # Skip if score hasn't changed since last submission
        if score == manager._last_submitted_scores[idx]:
            results[f"mode_{mode_id}"] = {
                "status": "skipped", "message": "Score unchanged"}
            continue

        result, error = api_request(post_data={
            "type": "score",
            "player_id": uuid,
            "mode_id": mode_id,
            "score": score
        })

        if error:
            results[f"mode_{mode_id}"] = {
                "status": "error", "message": error}
        elif result.get('status') == 'success':
            manager._last_submitted_scores[idx] = score
            results[f"mode_{mode_id}"] = {
                "status": "success", "score": score}
        else:
            results[f"mode_{mode_id}"] = {
                "status": "error", "message": "API error"}

    return results
