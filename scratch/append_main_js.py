code_to_append = """

// ==========================================
// Theme Toggler (Dark / Light Theme System)
// Matches Notee (Light) and Muify (Dark) Aesthetics
// ==========================================

function getActiveTheme() {
    return localStorage.getItem('huma_theme') || 'dark';
}

function updateThemeUI(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    const icon = document.getElementById('themeToggleIcon');
    if (icon) {
        icon.textContent = (theme === 'light') ? '☀️' : '🌙';
    }
    const btn = document.getElementById('themeToggleBtn');
    if (btn) {
        btn.setAttribute('title', theme === 'light' ? 'Switch to Dark Mode' : 'Switch to Light Mode');
    }
}

function toggleTheme() {
    const current = getActiveTheme();
    const next = (current === 'light') ? 'dark' : 'light';
    localStorage.setItem('huma_theme', next);
    updateThemeUI(next);
    showToast(`Switched to ${next === 'light' ? 'Light' : 'Dark'} theme`, 'info', 2000);
}

// Initialize Theme on startup
document.addEventListener('DOMContentLoaded', () => {
    updateThemeUI(getActiveTheme());
    syncFavoritesUI();
});

// ==========================================
// Favorites & Liked Songs System
// Synchronizes Hearts on Track Rows, Bento Cards & Player Bar
// ==========================================

function getLocalFavorites() {
    try {
        return JSON.parse(localStorage.getItem('huma_favorites') || '{}');
    } catch (e) {
        return {};
    }
}

function saveLocalFavorites(favs) {
    try {
        localStorage.setItem('huma_favorites', JSON.stringify(favs));
    } catch (e) {}
}

function isSongFavorited(songId) {
    if (!songId) return false;
    const favs = getLocalFavorites();
    return !!favs[String(songId)];
}

function syncFavoritesUI() {
    const favs = getLocalFavorites();
    // Update all track heart buttons on the page
    document.querySelectorAll('.btn-track-heart, .track-heart-btn, .like-btn').forEach(btn => {
        const id = btn.getAttribute('data-song-id') || btn.closest('[data-song-id]')?.getAttribute('data-song-id');
        if (id && favs[String(id)]) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    // Update player like button
    const playerLikeBtn = document.getElementById('playerLikeBtn');
    if (playerLikeBtn && window.hybridPlayer && window.hybridPlayer.currentTrack) {
        const currentId = window.hybridPlayer.currentTrack.id;
        if (currentId && favs[String(currentId)]) {
            playerLikeBtn.classList.add('active');
        } else {
            playerLikeBtn.classList.remove('active');
        }
    }
}

function toggleTrackFavorite(event, songId, title, artist, coverUrl, element) {
    if (event) {
        event.stopPropagation();
        event.preventDefault();
    }
    if (!songId) return;

    const favs = getLocalFavorites();
    const key = String(songId);
    const isNowFav = !favs[key];

    if (isNowFav) {
        favs[key] = {
            id: songId,
            title: title || 'Track',
            artist: artist || 'Unknown Artist',
            coverUrl: coverUrl || '',
            favoritedAt: new Date().toISOString()
        };
        showToast(`Saved "${title || 'Track'}" to Favorites`, 'success', 2500);
    } else {
        delete favs[key];
        showToast(`Removed from Favorites`, 'info', 2000);
    }

    saveLocalFavorites(favs);
    syncFavoritesUI();
}

function togglePlayerFavorite(button) {
    if (!window.hybridPlayer || !window.hybridPlayer.currentTrack) {
        showToast('No song is currently playing.', 'warning');
        return;
    }
    const track = window.hybridPlayer.currentTrack;
    toggleTrackFavorite(null, track.id, track.title, track.artist, track.coverUrl, button);
}

// Expose functions globally
window.toggleTheme = toggleTheme;
window.getActiveTheme = getActiveTheme;
window.updateThemeUI = updateThemeUI;
window.toggleTrackFavorite = toggleTrackFavorite;
window.togglePlayerFavorite = togglePlayerFavorite;
window.isSongFavorited = isSongFavorited;
window.syncFavoritesUI = syncFavoritesUI;
"""

with open("static/js/main.js", "r", encoding="utf-8") as f:
    orig = f.read()

with open("static/js/main.js", "w", encoding="utf-8") as f:
    f.write(orig + code_to_append)

print("static/js/main.js updated with theme toggle and favorites handlers!")
