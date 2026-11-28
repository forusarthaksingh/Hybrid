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
c.execute('SELECT id, title FROM songs')
for row in c.fetchall():
    cleaned = clean_song_title(row[1])
    if cleaned != row[1]:
        print(f'{row[0]}: \"{row[1]}\"\n   -> \"{cleaned}\"\n')
