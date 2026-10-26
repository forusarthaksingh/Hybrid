/**
 * Hybrid Music Listener - Playlists Management JavaScript
 * Supports playlist creation, renaming, deletion, track addition, removal, and reordering.
 */

// Modal open/close helpers
function openCreatePlaylistModal() {
    const modal = document.getElementById('createPlaylistModal');
    if (modal) {
        modal.classList.add('show');
        const input = document.getElementById('newPlaylistName');
        if (input) {
            input.value = '';
            setTimeout(() => input.focus(), 100);
        }
    }
}

function closeCreatePlaylistModal() {
    const modal = document.getElementById('createPlaylistModal');
    if (modal) modal.classList.remove('show');
}

async function submitCreatePlaylist(e) {
    e.preventDefault();
    const nameInput = document.getElementById('newPlaylistName');
    const name = nameInput ? nameInput.value.trim() : '';

    if (!name) {
        showToast('Playlist name cannot be empty.', 'warning');
        return;
    }

    const res = await fetchWithCsrf('/api/playlists', {
        method: 'POST',
        body: { name }
    });

    if (res.ok && res.data.success) {
        closeCreatePlaylistModal();
        showToast(res.data.message || 'Playlist created!', 'success');
        // Redirect or reload seamlessly
        if (res.data.playlist && res.data.playlist.id) {
            if (window.navigateTo) {
                window.navigateTo(`/playlists/${res.data.playlist.id}`);
            } else {
                window.location.href = `/playlists/${res.data.playlist.id}`;
            }
        } else {
            if (window.navigateTo) {
                window.navigateTo(window.location.href, false);
            } else {
                window.location.reload();
            }
        }
    } else {
        showToast(res.data.error || 'Failed to create playlist.', 'error');
    }
}

function openRenamePlaylistModal(id, currentName) {
    const modal = document.getElementById('renamePlaylistModal');
    if (modal) {
        document.getElementById('renamePlaylistId').value = id;
        const nameInput = document.getElementById('renamePlaylistName');
        nameInput.value = currentName;
        modal.classList.add('show');
        setTimeout(() => nameInput.focus(), 100);
    }
}

function closeRenamePlaylistModal() {
    const modal = document.getElementById('renamePlaylistModal');
    if (modal) modal.classList.remove('show');
}

async function submitRenamePlaylist(e) {
    e.preventDefault();
    const id = document.getElementById('renamePlaylistId').value;
    const newName = document.getElementById('renamePlaylistName').value.trim();

    if (!newName) {
        showToast('Name cannot be empty.', 'warning');
        return;
    }

    const res = await fetchWithCsrf(`/api/playlists/${id}/rename`, {
        method: 'POST',
        body: { name: newName }
    });

    if (res.ok && res.data.success) {
        closeRenamePlaylistModal();
        showToast('Playlist renamed.', 'success');
        const heroTitle = document.getElementById('playlistHeroTitle');
        if (heroTitle) heroTitle.textContent = newName;
        const cardName = document.getElementById(`plName-${id}`);
        if (cardName) cardName.textContent = newName;
    } else {
        showToast(res.data.error || 'Failed to rename playlist.', 'error');
    }
}

async function confirmDeletePlaylist(id, name) {
    if (!confirm(`Are you sure you want to delete the playlist "${name}"? Tracks inside will not be deleted from your library.`)) {
        return;
    }

    const res = await fetchWithCsrf(`/api/playlists/${id}`, { method: 'DELETE' });
    if (res.ok && res.data.success) {
        showToast('Playlist deleted.', 'info');
        if (window.location.pathname.includes(`/playlists/${id}`)) {
            if (window.navigateTo) {
                window.navigateTo('/playlists');
            } else {
                window.location.href = '/playlists';
            }
        } else {
            const card = document.getElementById(`playlistCard-${id}`);
            if (card) card.remove();
        }
    } else {
        showToast(res.data.error || 'Failed to delete playlist.', 'error');
    }
}

async function addSongToPlaylist(playlistId, songId) {
    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/songs`, {
        method: 'POST',
        body: { song_id: songId }
    });

    if (res.ok && res.data.success) {
        showToast(res.data.message || 'Added to playlist!', 'success');
    } else {
        showToast(res.data.error || 'Could not add to playlist.', 'error');
    }
}

async function removeSongFromPlaylist(playlistId, songId) {
    if (!confirm('Remove track from this playlist?')) return;

    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/songs/${songId}`, {
        method: 'DELETE'
    });

    if (res.ok && res.data.success) {
        showToast('Track removed from playlist.', 'info');
        const row = document.querySelector(`tr[data-song-id="${songId}"]`);
        if (row) row.remove();
        // Update track numbers
        document.querySelectorAll('#playlistTracksTable .track-number').forEach((num, i) => {
            num.textContent = i + 1;
        });
    } else {
        showToast(res.data.error || 'Could not remove track.', 'error');
    }
}

// Track reordering in playlist
async function moveTrackPosition(btn, direction) {
    const row = btn.closest('.playlist-track-item');
    if (!row) return;

    const tbody = row.parentElement;
    if (direction === -1 && row.previousElementSibling) {
        tbody.insertBefore(row, row.previousElementSibling);
    } else if (direction === 1 && row.nextElementSibling) {
        tbody.insertBefore(row.nextElementSibling, row);
    } else {
        return;
    }

    // Renumber rows visually
    tbody.querySelectorAll('.track-number').forEach((el, idx) => {
        el.textContent = idx + 1;
    });

    // Gather reordered IDs
    const playlistId = document.getElementById('playlistDetailPage').getAttribute('data-playlist-id');
    const songIds = Array.from(tbody.querySelectorAll('.playlist-track-item')).map(r => 
        parseInt(r.getAttribute('data-song-id'))
    );

    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/reorder`, {
        method: 'POST',
        body: { song_ids: songIds }
    });

    if (!res.ok || !res.data.success) {
        showToast('Failed to save playlist track order.', 'error');
    }
}

// Play entire playlist
async function playCurrentPlaylist(playlistId) {
    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/tracks`, { method: 'GET' });
    if (res.ok && res.data.success && res.data.tracks.length > 0) {
        const tracks = res.data.tracks.map(t => ({
            id: t.id,
            title: t.title,
            artist: t.artist,
            audioUrl: `/api/songs/${t.id}/audio`,
            coverUrl: `/api/songs/${t.id}/cover`
        }));
        if (window.playerInstance) {
            window.playerInstance.playTrack(tracks[0], tracks);
            showToast(`Playing playlist "${res.data.playlist_name}".`, 'info');
        }
    } else {
        showToast('No tracks to play in this playlist.', 'warning');
    }
}

// Add songs modal helpers
function openAddSongsModal() {
    const modal = document.getElementById('addSongsModal');
    if (modal) modal.classList.add('show');
}

function closeAddSongsModal() {
    const modal = document.getElementById('addSongsModal');
    if (modal) {
        modal.classList.remove('show');
        window.location.reload();
    }
}

async function addTrackToThisPlaylist(playlistId, songId, button) {
    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/songs`, {
        method: 'POST',
        body: { song_id: songId }
    });

    if (res.ok && res.data.success) {
        button.textContent = '✓ Added';
        button.disabled = true;
        button.classList.remove('btn-secondary');
        button.classList.add('btn-primary');
        showToast(res.data.message || 'Added to playlist!', 'success');
    } else {
        showToast(res.data.error || 'Failed to add song.', 'error');
    }
}

function filterLibrarySongs(query) {
    const q = query.toLowerCase().trim();
    document.querySelectorAll('.available-song-row').forEach(row => {
        const text = row.getAttribute('data-search-text') || '';
        row.style.display = text.includes(q) ? 'flex' : 'none';
    });
}
