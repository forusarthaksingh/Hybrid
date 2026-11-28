import sqlite3
import re

def clean_song_title(title: str) -> str:
    if not title:
        return ""
    t = title
    # Remove bracketed video / audio tags
    t = re.sub(r'(?i)[(\[]\s*(?:official\s+)?(?:music\s+)?video\s*[)\]]', '', t)
    t = re.sub(r'(?i)[(\[]\s*(?:official\s+)?lyric\s+video\s*[)\]]', '', t)
    t = re.sub(r'(?i)[(\[]\s*(?:hd|4k|8k)\s+video\s*[)\]]', '', t)
    t = re.sub(r'(?i)[(\[]\s*(?:3d|4d)\s+(?:audio|sound)?\s*[)\]]', '', t)
    # Remove trailing pipe video tags like "| Official Music Video", "| Video"
    t = re.sub(r'(?i)\|\s*(?:official\s+)?(?:music\s+)?video\s*$', '', t)
    t = re.sub(r'(?i)\s+official\s+video\s*$', '', t)
    # Remove keywords 3D, 4D, Video (case-insensitive)
    t = re.sub(r'(?i)\b(3D|4D|Video)\b', '', t)
    # Clean up empty brackets or brackets containing only spaces/punctuation
    t = re.sub(r'\(\s*[-:|,]?\s*\)', '', t)
    t = re.sub(r'\[\s*[-:|,]?\s*\]', '', t)
    # Clean up prefixes like "Full Video:" or "Official:"
    t = re.sub(r'(?i)^\s*(?:full|official)?\s*:\s*', '', t)
    # Clean up double separators
    t = re.sub(r'\s*\|\s*\|\s*', ' | ', t)
    t = re.sub(r'\s*-\s*-\s*', ' - ', t)
    t = re.sub(r'\s*:\s*:\s*', ': ', t)
    # Remove leading/trailing pipes, hyphens, colons
    t = re.sub(r'^\s*[-|:]+\s*', '', t)
    t = re.sub(r'\s*[-|:]+\s*$', '', t)
    # Collapse whitespace
    t = re.sub(r'\s{2,}', ' ', t)
    return t.strip()

conn = sqlite3.connect('database/music.db')
c = conn.cursor()

# 1. Clean existing song titles
c.execute('SELECT id, title FROM songs')
songs = c.fetchall()
updated_count = 0
for s_id, title in songs:
    cleaned = clean_song_title(title)
    if cleaned != title:
        c.execute('UPDATE songs SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?', (cleaned, s_id))
        updated_count += 1
        print(f"Updated song {s_id}: '{title}' -> '{cleaned}'")

# 2. Ensure every user has a default 'Favourites' playlist
c.execute('SELECT id, username FROM users')
users = c.fetchall()
fav_created = 0
for u_id, uname in users:
    c.execute("SELECT id FROM playlists WHERE user_id = ? AND LOWER(name) IN ('favourites', 'favorites')", (u_id,))
    row = c.fetchone()
    if not row:
        c.execute("INSERT INTO playlists (user_id, name, created_at, updated_at, play_count) VALUES (?, 'Favourites', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0)", (u_id,))
        fav_created += 1
        print(f"Created 'Favourites' playlist for user {u_id} ({uname})")
    else:
        # Standardize name to Favourites
        c.execute("UPDATE playlists SET name = 'Favourites' WHERE id = ?", (row[0],))

conn.commit()
conn.close()
print(f"Migration completed: {updated_count} songs cleaned, {fav_created} 'Favourites' playlists created.")
