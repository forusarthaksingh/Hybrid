import sqlite3

conn = sqlite3.connect('database/music.db')
c = conn.cursor()

c.execute('SELECT id, title FROM songs')
songs = c.fetchall()
flagged = []
for sid, title in songs:
    t = title.lower()
    if '3d' in t or '4d' in t or 'video' in t:
        flagged.append((sid, title))
print(f'Total songs: {len(songs)}, Flagged: {len(flagged)}')
if flagged:
    print('Remaining flagged:', flagged[:5])

c.execute('SELECT COUNT(*) FROM users')
user_count = c.fetchone()[0]
c.execute("SELECT COUNT(*) FROM playlists WHERE LOWER(name) = 'favourites'")
fav_count = c.fetchone()[0]
print(f'Users: {user_count}, Favourites playlists: {fav_count}')
conn.close()
