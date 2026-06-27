# spotify-wipe

A small, cross-platform Python CLI that wipes your Spotify library back to a **blank
canvas** — removes **all your playlists** (both the ones you created and the ones you
follow from others) and, optionally, **all your Liked Songs**.

Useful when you want a fresh start without manually deleting hundreds of playlists in
the Spotify app one by one.

> **How "delete" works on Spotify:** Spotify's API has no hard-delete for playlists.
> You *unfollow* a playlist; for a playlist you own, unfollowing **is** deletion —
> exactly what the official app's "Delete" button does. This tool uses the same
> mechanism.

## Safety first

This tool is built to be hard to misuse:

- **Dry run by default.** Running it with no flags only *lists* what would be removed
  and changes nothing.
- **Automatic backup.** Before any deletion it writes a timestamped JSON of every
  playlist (names + full track lists with Spotify URIs) and every Liked Song.
- **Typed confirmation.** Actual deletion requires `--confirm` *and* typing `WIPE`.
- **Recoverable.** Even after deletion, Spotify keeps removed playlists for ~90 days
  (see [Recovery](#recovery) below).

## What it can and can't clear

| Item | Cleared? |
|------|----------|
| Playlists you created | ✅ Deleted (recoverable ~90 days) |
| Playlists you follow from others | ✅ Removed from library (re-followable anytime) |
| Liked Songs | ✅ Removed (unless `--playlists-only`) |
| Saved albums, followed artists, podcasts | ❌ Out of scope |
| Home-page suggestions (Discover Weekly, Daily Mixes, recommendations) | ❌ Not possible — these aren't library items, have no delete endpoint, and regenerate automatically |

Your **Library** becomes empty. Your **Home** feed will still show Spotify's
auto-generated suggestions — nothing can change that via the API.

This tool does **not** affect your **Spotify Wrapped** — that's derived from your
server-side listening history, which is independent of your library contents.

## Setup

### 1. Install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Register a free Spotify app (one-time)

1. Go to <https://developer.spotify.com/dashboard> and log in.
2. Click **Create app**. Name/description can be anything.
3. Under **Redirect URIs**, add **exactly**:

   ```
   http://127.0.0.1:8888/callback
   ```

   ⚠️ Spotify requires the loopback IP `127.0.0.1` with a port — **`localhost` is
   rejected**.
4. For **APIs used**, select **Web API**. Save.
5. Open the app's **Settings** and copy the **Client ID** and **Client Secret**.

### 3. Add your credentials

```bash
cp .env.example .env
```

Edit `.env` and paste your Client ID and Client Secret. Keep the redirect URI as is
(it must match what you entered in step 2). `.env` is gitignored — your secrets never
get committed.

## Usage

**Always start with a dry run** (the default — no flags):

```bash
python spotify_wipe.py
```

The first run opens your browser to authorize the app. After that it prints a summary
of every playlist + your Liked Songs count, writes a backup to `backups/`, and
**deletes nothing**.

When the list looks right, actually delete:

```bash
python spotify_wipe.py --confirm
```

You'll be asked to type `WIPE` to proceed, then it removes everything in scope.

### Options

| Flag | Effect |
|------|--------|
| *(none)* | Dry run — list + backup, no deletion |
| `--confirm` | Actually delete (after typing `WIPE`) |
| `--playlists-only` | Only act on playlists (keep Liked Songs) |
| `--liked-only` | Only act on Liked Songs (keep playlists) |
| `--no-backup` | Skip the JSON backup |

## Backups

Before deleting, the tool writes
`backups/spotify_backup_<timestamp>.json` containing every playlist (name, owner, and
full track list with Spotify URIs) and every Liked Song. The `backups/` directory is
gitignored. Keep these files — the stored URIs let you rebuild playlists or re-add
liked songs later.

## Recovery

Deletion is reversible for a while:

- **Playlists you created:** recover within ~90 days at
  <https://www.spotify.com/account/recover-playlists/> — it restores the playlist
  *with its tracks* in one click. After ~90 days they're purged permanently; use your
  backup JSON instead.
- **Playlists you followed:** just re-follow them (links/IDs are in your backup).
- **Liked Songs:** re-add from the backup's track URIs.

There's no built-in one-click "undo all", so treat `--confirm` as serious.

## Notes

- Tested against `spotipy` 2.26.0. That version's
  `current_user_saved_tracks_delete()` targets the wrong endpoint and returns HTTP
  400; this tool calls the correct `DELETE /me/tracks` endpoint directly to work
  around it.
- Liked Songs with thousands of tracks are handled via pagination and 50-per-batch
  deletes, with light rate-limit backoff.

## License

[MIT](LICENSE)
