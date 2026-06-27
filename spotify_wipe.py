#!/usr/bin/env python3
"""
spotify_wipe.py — wipe your Spotify library to a blank canvas.

Removes ALL playlists (ones you created AND ones you follow from others) and,
optionally, all your Liked Songs. Spotify has no "delete playlist" endpoint;
unfollowing a playlist you own *is* deletion, so that's what this does.

Safe by default: with no flags it runs a DRY RUN (shows what would be removed and
changes nothing). Add --confirm to actually delete. A timestamped JSON backup of
everything is written before any deletion unless you pass --no-backup.

  python spotify_wipe.py                 # dry run (playlists + liked songs)
  python spotify_wipe.py --confirm       # actually delete
  python spotify_wipe.py --playlists-only
  python spotify_wipe.py --liked-only
  python spotify_wipe.py --confirm --no-backup
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime

try:
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth
    from spotipy.exceptions import SpotifyException
except ImportError:
    sys.exit("Missing dependency. Run: pip install -r requirements.txt")

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    # python-dotenv is optional if env vars are set another way.
    pass

SCOPES = (
    "playlist-read-private "
    "playlist-read-collaborative "
    "playlist-modify-public "
    "playlist-modify-private "
    "user-library-read "
    "user-library-modify"
)

CONFIRM_PHRASE = "WIPE"
BACKUP_DIR = "backups"
# Spotify caps several endpoints at 50 items per request.
PAGE = 50


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
def get_client():
    missing = [
        k for k in ("SPOTIPY_CLIENT_ID", "SPOTIPY_CLIENT_SECRET", "SPOTIPY_REDIRECT_URI")
        if not os.environ.get(k)
    ]
    if missing:
        sys.exit(
            "Missing required environment variables: "
            + ", ".join(missing)
            + "\nCopy .env.example to .env and fill it in (see README)."
        )
    auth = SpotifyOAuth(scope=SCOPES, open_browser=True)
    return spotipy.Spotify(auth_manager=auth, retries=5, status_retries=5)


# --------------------------------------------------------------------------- #
# Data gathering
# --------------------------------------------------------------------------- #
def fetch_playlists(sp):
    """Return a list of all playlists in the user's library."""
    playlists = []
    offset = 0
    while True:
        page = sp.current_user_playlists(limit=PAGE, offset=offset)
        items = page.get("items", [])
        for pl in items:
            if not pl:  # Spotify occasionally returns null entries.
                continue
            playlists.append({
                "id": pl["id"],
                "name": pl.get("name") or "(untitled)",
                "owner": (pl.get("owner") or {}).get("id", ""),
                "public": pl.get("public"),
                "tracks_total": (pl.get("tracks") or {}).get("total", 0),
            })
        if page.get("next"):
            offset += PAGE
        else:
            break
    return playlists


def fetch_playlist_tracks(sp, playlist_id):
    """Return a flat list of {name, artists, uri} for a playlist (for backup)."""
    tracks = []
    offset = 0
    while True:
        page = sp.playlist_items(
            playlist_id,
            limit=100,
            offset=offset,
            fields="items(track(name,uri,artists(name))),next",
            additional_types=("track",),
        )
        for it in page.get("items", []):
            t = (it or {}).get("track")
            if not t:
                continue
            tracks.append({
                "name": t.get("name"),
                "artists": [a.get("name") for a in (t.get("artists") or [])],
                "uri": t.get("uri"),
            })
        if page.get("next"):
            offset += 100
        else:
            break
    return tracks


def fetch_liked_songs(sp):
    """Return a list of {name, artists, uri, id} for all Liked Songs."""
    liked = []
    offset = 0
    while True:
        page = sp.current_user_saved_tracks(limit=PAGE, offset=offset)
        for it in page.get("items", []):
            t = (it or {}).get("track")
            if not t:
                continue
            liked.append({
                "id": t.get("id"),
                "name": t.get("name"),
                "artists": [a.get("name") for a in (t.get("artists") or [])],
                "uri": t.get("uri"),
            })
        if page.get("next"):
            offset += PAGE
        else:
            break
    return liked


# --------------------------------------------------------------------------- #
# Backup
# --------------------------------------------------------------------------- #
def write_backup(sp, me, playlists, liked, want_playlists, want_liked):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(BACKUP_DIR, f"spotify_backup_{stamp}.json")

    data = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "user": me.get("id"),
        "playlists": [],
        "liked_songs": [],
    }

    if want_playlists:
        print(f"Backing up {len(playlists)} playlists (fetching track lists)...")
        for i, pl in enumerate(playlists, 1):
            print(f"  [{i}/{len(playlists)}] {pl['name']}", flush=True)
            entry = dict(pl)
            entry["tracks"] = fetch_playlist_tracks(sp, pl["id"])
            data["playlists"].append(entry)

    if want_liked:
        data["liked_songs"] = liked

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"Backup written to {path}\n")
    return path


# --------------------------------------------------------------------------- #
# Deletion
# --------------------------------------------------------------------------- #
def delete_playlists(sp, playlists):
    removed, failed = 0, 0
    total = len(playlists)
    for i, pl in enumerate(playlists, 1):
        try:
            sp.current_user_unfollow_playlist(pl["id"])
            removed += 1
            print(f"  [{i}/{total}] removed \"{pl['name']}\"", flush=True)
        except SpotifyException as e:
            failed += 1
            print(f"  [{i}/{total}] FAILED \"{pl['name']}\": {e}", file=sys.stderr)
        time.sleep(0.05)
    return removed, failed


def delete_liked(sp, liked):
    ids = [t["id"] for t in liked if t.get("id")]
    removed, failed = 0, 0
    for i in range(0, len(ids), PAGE):
        chunk = ids[i:i + PAGE]
        try:
            # NOTE: spotipy 2.26's current_user_saved_tracks_delete() targets the
            # wrong endpoint (me/library?uris=) and 400s. Call the correct Web API
            # endpoint directly: DELETE /me/tracks?ids=<bare ids, max 50>.
            sp._delete("me/tracks/?ids=" + ",".join(chunk))
            removed += len(chunk)
            print(f"  removed {removed}/{len(ids)} liked songs", flush=True)
        except SpotifyException as e:
            failed += len(chunk)
            print(f"  FAILED batch starting at {i}: {e}", file=sys.stderr)
        time.sleep(0.1)
    return removed, failed


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #
def print_summary(me, playlists, liked, want_playlists, want_liked):
    uid = me.get("id")
    print(f"\nLogged in as: {me.get('display_name') or uid} ({uid})\n")

    if want_playlists:
        owned = [p for p in playlists if p["owner"] == uid]
        followed = [p for p in playlists if p["owner"] != uid]
        print(f"Playlists: {len(playlists)} total "
              f"({len(owned)} created by you, {len(followed)} followed from others)")
        for p in playlists:
            tag = "owned" if p["owner"] == uid else f"by {p['owner']}"
            print(f"  - {p['name']}  [{p['tracks_total']} tracks, {tag}]")
        print()

    if want_liked:
        print(f"Liked Songs: {len(liked)} tracks\n")


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    ap = argparse.ArgumentParser(description="Wipe your Spotify library clean.")
    ap.add_argument("--confirm", action="store_true",
                    help="Actually delete. Without this, runs a dry run.")
    ap.add_argument("--playlists-only", action="store_true",
                    help="Only act on playlists (skip Liked Songs).")
    ap.add_argument("--liked-only", action="store_true",
                    help="Only act on Liked Songs (skip playlists).")
    ap.add_argument("--no-backup", action="store_true",
                    help="Skip writing the JSON backup.")
    args = ap.parse_args()

    if args.playlists_only and args.liked_only:
        sys.exit("--playlists-only and --liked-only are mutually exclusive.")

    want_playlists = not args.liked_only
    want_liked = not args.playlists_only

    sp = get_client()
    me = sp.me()

    print("Scanning your library...")
    playlists = fetch_playlists(sp) if want_playlists else []
    liked = fetch_liked_songs(sp) if want_liked else []

    print_summary(me, playlists, liked, want_playlists, want_liked)

    has_work = (want_playlists and playlists) or (want_liked and liked)
    if not has_work:
        print("Nothing to remove — your library is already empty for this scope.")
        return

    # Backup (default on) — runs in both dry-run and confirm modes.
    if not args.no_backup:
        write_backup(sp, me, playlists, liked, want_playlists, want_liked)

    if not args.confirm:
        print("DRY RUN — nothing was deleted.")
        print("Re-run with --confirm to permanently remove the items listed above.")
        return

    # Real deletion path: require a typed confirmation.
    print("\n*** THIS IS IRREVERSIBLE. ***")
    print("Playlists you created will be deleted for good.")
    try:
        answer = input(f'Type "{CONFIRM_PHRASE}" to proceed (anything else aborts): ')
    except (EOFError, KeyboardInterrupt):
        print("\nAborted.")
        return
    if answer.strip() != CONFIRM_PHRASE:
        print("Confirmation did not match. Aborted. Nothing was deleted.")
        return

    pl_removed = pl_failed = lk_removed = lk_failed = 0

    if want_playlists and playlists:
        print(f"\nDeleting {len(playlists)} playlists...")
        pl_removed, pl_failed = delete_playlists(sp, playlists)

    if want_liked and liked:
        print(f"\nRemoving {len(liked)} liked songs...")
        lk_removed, lk_failed = delete_liked(sp, liked)

    print("\nDone.")
    if want_playlists:
        print(f"  Playlists removed: {pl_removed}  (failed: {pl_failed})")
    if want_liked:
        print(f"  Liked songs removed: {lk_removed}  (failed: {lk_failed})")
    print("\nReload Spotify to see your blank canvas. (Home will still show "
          "algorithmic suggestions — those can't be removed via the API.)")


if __name__ == "__main__":
    main()
