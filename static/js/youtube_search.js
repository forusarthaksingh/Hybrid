/**
 * Spotify-Styled YouTube Search, Live Stream & Save Controller
 * Provides real-time query handling, live audio streaming without saving to database/disk,
 * Spotify split layout, category browsing, and one-click saving.
 */

let isYtSearching = false;
let currentYtQuery = '';
let currentSearchId = 0;
let currentYtResults = [];
let liveLoadingTrackId = null;

function initYoutubeSearch() {
    const searchForm = document.getElementById('ytSearchForm');
    const searchInput = document.getElementById('ytSearchInput');
    const clearBtn = document.getElementById('btnYtClear');

    if (!searchForm || !searchInput) {
        return; // Not on the search page
    }

    // Input events: show/hide clear button
    searchInput.addEventListener('input', () => {
        if (clearBtn) {
            clearBtn.style.display = searchInput.value.trim().length > 0 ? 'flex' : 'none';
        }
    });

    // Enter key handling on input
    searchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            e.stopPropagation();
            if (e.stopImmediatePropagation) e.stopImmediatePropagation();
            handleYoutubeSearch(e);
            return false;
        }
    });

    // Explicit submit event suppression on form
    searchForm.addEventListener('submit', (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (e.stopImmediatePropagation) e.stopImmediatePropagation();
        handleYoutubeSearch(e);
        return false;
    });

    if (clearBtn) {
        clearBtn.style.display = searchInput.value.trim().length > 0 ? 'flex' : 'none';
    }

    // Auto-search if page opened with an initial query
    const initialQuery = searchInput.value.trim();
    if (initialQuery && initialQuery !== currentYtQuery) {
        executeSearch(initialQuery);
    }

    // Eagerly instantiate audio player singleton if not ready
    getPlayer();

    // Listen to global audio player events to keep UI in sync
    setupAudioPlayerListeners();
}

function setupAudioPlayerListeners() {
    const audio = document.getElementById('globalAudioPlayer');
    if (!audio || audio.hasAttribute('data-yt-listeners')) return;

    audio.setAttribute('data-yt-listeners', 'true');
    audio.addEventListener('play', () => syncLivePlayingButtons());
    audio.addEventListener('pause', () => syncLivePlayingButtons());
    audio.addEventListener('ended', () => syncLivePlayingButtons());
    audio.addEventListener('loadedmetadata', () => syncLivePlayingButtons());
}

function handleYoutubeSearch(e) {
    if (e) {
        e.preventDefault();
        e.stopPropagation();
        if (e.stopImmediatePropagation) e.stopImmediatePropagation();
    }
    const input = document.getElementById('ytSearchInput');
    const query = input ? input.value.trim() : '';
    if (!query) return false;
    executeSearch(query);
    return false;
}

function clearSearch() {
    const input = document.getElementById('ytSearchInput');
    const clearBtn = document.getElementById('btnYtClear');
    const resultsSec = document.getElementById('ytResultsSection');
    const browseSec = document.getElementById('ytBrowseSection');
    const errorSec = document.getElementById('ytErrorSection');
    const loadingSec = document.getElementById('ytLoadingSection');

    if (input) {
        input.value = '';
        input.focus();
    }
    if (clearBtn) clearBtn.style.display = 'none';
    if (resultsSec) resultsSec.style.display = 'none';
    if (errorSec) errorSec.style.display = 'none';
    if (loadingSec) loadingSec.style.display = 'none';
    if (browseSec) browseSec.style.display = 'block';

    currentYtQuery = '';
    currentYtResults = [];
}

function triggerGenreSearch(genre) {
    const input = document.getElementById('ytSearchInput');
    const clearBtn = document.getElementById('btnYtClear');
    if (input) {
        input.value = genre;
        if (clearBtn) clearBtn.style.display = 'flex';
        executeSearch(genre);
    }
}

async function executeSearch(query) {
    const cleanQuery = query.trim();
    if (!cleanQuery) return;

    const thisSearchId = ++currentSearchId;
    isYtSearching = true;
    currentYtQuery = cleanQuery;

    const browseSec = document.getElementById('ytBrowseSection');
    const loadingSec = document.getElementById('ytLoadingSection');
    const errorSec = document.getElementById('ytErrorSection');
    const resultsSec = document.getElementById('ytResultsSection');
    const searchBtn = document.getElementById('btnYtSearchSubmit');

    if (browseSec) browseSec.style.display = 'none';
    if (errorSec) errorSec.style.display = 'none';
    if (resultsSec) resultsSec.style.display = 'none';
    if (loadingSec) loadingSec.style.display = 'block';

    if (searchBtn) {
        searchBtn.disabled = true;
        searchBtn.classList.add('loading');
    }

    try {
        const res = await fetchWithCsrf('/api/youtube/search', {
            method: 'POST',
            body: { query: cleanQuery }
        });

        // Drop stale search results if another query was launched
        if (thisSearchId !== currentSearchId) {
            return;
        }

        if (loadingSec) loadingSec.style.display = 'none';

        if (res.ok && res.data && res.data.success && Array.isArray(res.data.results) && res.data.results.length > 0) {
            currentYtResults = res.data.results;
            renderSpotifyResults(cleanQuery, res.data.results);
            if (resultsSec) resultsSec.style.display = 'block';
            syncLivePlayingButtons();
        } else {
            const errorMsg = (res.data && res.data.error) || 'No matching songs found. Try a different title or artist.';
            showSearchError(errorMsg);
        }
    } catch (err) {
        if (thisSearchId !== currentSearchId) return;
        if (loadingSec) loadingSec.style.display = 'none';
        showSearchError('Search failed due to a network interruption. Please try again.');
    } finally {
        if (thisSearchId === currentSearchId) {
            isYtSearching = false;
            if (searchBtn) {
                searchBtn.disabled = false;
                searchBtn.classList.remove('loading');
            }
        }
    }
}

function showSearchError(message) {
    const errorSec = document.getElementById('ytErrorSection');
    const errorMsgEl = document.getElementById('ytErrorMessage');
    if (errorMsgEl) errorMsgEl.textContent = message;
    if (errorSec) errorSec.style.display = 'flex';
}

function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/[&<>'"]/g, 
        tag => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[tag] || tag)
    );
}

/**
 * Render Spotify's iconic split search results layout:
 * - Left side: Top Result card with Play Live & Save actions
 * - Right side: Top 4 songs compact tracklist with hover play
 * - Bottom: Full grid of more matching songs with live play & save
 */
function renderSpotifyResults(query, tracks) {
    const queryDisplay = document.getElementById('ytDisplayQuery');
    if (queryDisplay) queryDisplay.textContent = query;

    const topResult = tracks[0];
    const songListTracks = tracks.slice(0, Math.min(5, tracks.length));
    const extraTracks = tracks.slice(1);

    // 1. Render Top Result Card
    const topResultContainer = document.getElementById('ytTopResultContainer');
    if (topResultContainer && topResult) {
        const isLocalTop = !!topResult.is_local;
        const topPlayTitle = isLocalTop ? 'Play from library' : 'Play live';
        const topPlayText = isLocalTop ? 'Play' : 'Play Live';

        topResultContainer.innerHTML = `
            <div class="spotify-top-card" id="topCard-${escapeHtml(topResult.id)}">
                <div class="top-card-image-wrap">
                    <img src="${escapeHtml(topResult.thumbnail_url)}" 
                         alt="${escapeHtml(topResult.title)}" 
                         class="top-card-thumb" 
                         loading="lazy" 
                         onerror="this.src='/static/images/default-cover.svg'">
                    <button type="button" class="top-card-preview-btn" id="btnLiveTopPlay-${escapeHtml(topResult.id)}" 
                            onclick="playLiveTrack('${escapeHtml(topResult.id)}')" 
                            title="${topPlayTitle}">
                        <svg class="play-icon-svg" width="22" height="22" viewBox="0 0 24 24" fill="#000000">
                            <polygon points="6 4 20 12 6 20 6 4"></polygon>
                        </svg>
                    </button>
                </div>
                <h3 class="top-card-title" id="topCardTitle-${escapeHtml(topResult.id)}" title="${escapeHtml(topResult.title)}">${escapeHtml(topResult.title)}</h3>
                <div class="top-card-meta">
                    <span class="top-card-artist" title="${escapeHtml(topResult.channel)}">${escapeHtml(topResult.channel)}</span>
                    <span class="top-card-badge">Song</span>
                    ${topResult.formatted_views ? `<span class="top-card-views">• ${escapeHtml(topResult.formatted_views)}</span>` : ''}
                </div>
                <div class="top-card-actions">
                    <button type="button" class="spotify-btn-play-live" id="btnLiveTopAction-${escapeHtml(topResult.id)}" 
                            onclick="playLiveTrack('${escapeHtml(topResult.id)}')">
                        <svg class="action-play-svg" width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                            <polygon points="6 4 20 12 6 20 6 4"></polygon>
                        </svg>
                        <span class="live-action-text">${topPlayText}</span>
                    </button>
                    <button type="button" class="spotify-btn-save playlist-btn" id="btnPlaylistTop-${escapeHtml(topResult.id)}" 
                            onclick="openAddToPlaylistModal('${escapeHtml(topResult.id)}')">
                        <svg class="save-icon-plus" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
                            <line x1="12" y1="5" x2="12" y2="19"></line>
                            <line x1="5" y1="12" x2="19" y2="12"></line>
                        </svg>
                        <span class="save-btn-text">Add to Playlist</span>
                    </button>
                </div>
            </div>
        `;

        // If track is not yet locally cached, pre-fetch lyrics & first 10s audio
        if (!isLocalTop) {
            prefetchTopRecommendation(topResult, currentSearchId);
        }
    }

    // 2. Render Songs List (Right Column)
    const songsListContainer = document.getElementById('ytSongsListContainer');
    if (songsListContainer) {
        songsListContainer.innerHTML = '';
        songListTracks.forEach((track, idx) => {
            const isLocalTrack = !!track.is_local;
            const rowAddBtn = `
                <button class="spotify-row-save-btn playlist-add-btn" id="btnAddRow-${escapeHtml(track.id)}" 
                        title="Add to Playlist" 
                        onclick="event.stopPropagation(); openAddToPlaylistModal('${escapeHtml(track.id)}')">
                    <svg class="save-icon-plus" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
                        <line x1="12" y1="5" x2="12" y2="19"></line>
                        <line x1="5" y1="12" x2="19" y2="12"></line>
                    </svg>
                </button>
            `;

            const row = document.createElement('div');
            row.className = 'spotify-song-row';
            row.id = `songRow-${track.id}`;
            row.innerHTML = `
                <div class="song-row-left" onclick="playLiveTrack('${escapeHtml(track.id)}')">
                    <div class="song-row-num-wrap">
                        <span class="song-row-number">${idx + 1}</span>
                        <button type="button" class="song-row-play-btn" id="btnLiveRow-${escapeHtml(track.id)}" 
                                title="${isLocalTrack ? 'Play track' : 'Play live stream'}">
                            <svg class="row-play-svg" width="12" height="12" viewBox="0 0 24 24" fill="#000000">
                                <polygon points="6 4 20 12 6 20 6 4"></polygon>
                            </svg>
                        </button>
                    </div>
                    <div class="song-row-thumb-wrap">
                        <img src="${escapeHtml(track.thumbnail_url)}" 
                             alt="${escapeHtml(track.title)}" 
                             class="song-row-thumb" 
                             loading="lazy" 
                             onerror="this.src='/static/images/default-cover.svg'">
                    </div>
                    <div class="song-row-info">
                        <div class="song-row-title" title="${escapeHtml(track.title)}">${escapeHtml(track.title)}</div>
                        <div class="song-row-artist" title="${escapeHtml(track.channel)}">${escapeHtml(track.channel)}</div>
                    </div>
                </div>
                <div class="song-row-right">
                    <span class="song-row-duration">${escapeHtml(track.duration_formatted)}</span>
                    ${rowAddBtn}
                </div>
            `;
            songsListContainer.appendChild(row);
        });
    }

    // 3. Render More Tracks Grid (Bottom Section)
    const moreSection = document.querySelector('.spotify-more-section');
    const moreGrid = document.getElementById('ytMoreGrid');
    if (moreGrid) {
        moreGrid.innerHTML = '';
        if (extraTracks.length === 0) {
            if (moreSection) moreSection.style.display = 'none';
        } else {
            if (moreSection) moreSection.style.display = 'block';
            extraTracks.forEach(track => {
                const isLocalTrack = !!track.is_local;
                const cardPlayText = isLocalTrack ? 'Play' : 'Play Live';
                const cardAddBtn = `
                    <button type="button" class="spotify-card-save-btn playlist-add-btn" id="btnAddCard-${escapeHtml(track.id)}" 
                            onclick="event.stopPropagation(); openAddToPlaylistModal('${escapeHtml(track.id)}')">
                        <svg class="save-icon-plus" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <line x1="12" y1="5" x2="12" y2="19"></line>
                            <line x1="5" y1="12" x2="19" y2="12"></line>
                        </svg>
                        <span>Playlist</span>
                    </button>
                `;

                const card = document.createElement('div');
                card.className = 'spotify-track-card';
                card.id = `moreCard-${track.id}`;
                card.innerHTML = `
                    <div class="card-thumb-wrap">
                        <img src="${escapeHtml(track.thumbnail_url)}" 
                             alt="${escapeHtml(track.title)}" 
                             class="card-thumb-img" 
                             loading="lazy" 
                             onerror="this.src='/static/images/default-cover.svg'">
                        <button type="button" class="card-play-hover-btn" id="btnLiveCardPlay-${escapeHtml(track.id)}" 
                                onclick="playLiveTrack('${escapeHtml(track.id)}')">
                            <svg class="card-play-svg" width="18" height="18" viewBox="0 0 24 24" fill="#000000">
                                <polygon points="6 4 20 12 6 20 6 4"></polygon>
                            </svg>
                        </button>
                        <span class="card-duration-badge">${escapeHtml(track.duration_formatted)}</span>
                    </div>
                    <h4 class="card-title" title="${escapeHtml(track.title)}">${escapeHtml(track.title)}</h4>
                    <div class="card-artist" title="${escapeHtml(track.channel)}">${escapeHtml(track.channel)}</div>
                    <div class="card-footer">
                        <button type="button" class="spotify-card-play-btn" id="btnLiveCardAction-${escapeHtml(track.id)}" 
                                onclick="playLiveTrack('${escapeHtml(track.id)}')">
                            <svg class="card-action-svg" width="13" height="13" viewBox="0 0 24 24" fill="currentColor">
                                <polygon points="6 4 20 12 6 20 6 4"></polygon>
                            </svg>
                            <span class="card-action-text">${cardPlayText}</span>
                        </button>
                        ${cardAddBtn}
                    </div>
                `;
                moreGrid.appendChild(card);
            });
        }
    }
}

/**
 * Automatically pre-download synced lyrics and the first 10 seconds of audio
 * for the #1 top search recommendation so clicking Play starts instantaneously.
 */
async function prefetchTopRecommendation(topResult, searchId, attempt = 0) {
    if (!topResult || !topResult.id || searchId !== currentSearchId) return;

    try {
        const res = await fetchWithCsrf('/api/youtube/prefetch', {
            method: 'POST',
            body: {
                video_id: topResult.id,
                title: topResult.title || '',
                artist: topResult.channel || '',
                duration: topResult.duration || 0
            }
        });

        if (searchId !== currentSearchId) return;

        if (res.ok && res.data && res.data.success) {
            const data = res.data;
            const player = getPlayer();

            // 1. Cache pre-downloaded lyrics into track and player
            if (Array.isArray(data.lyrics) && data.lyrics.length > 0) {
                topResult.lyrics = data.lyrics;
                if (player && typeof player.cacheTrackLyrics === 'function') {
                    player.cacheTrackLyrics('yt_' + topResult.id, data.lyrics);
                }
            }

            // 2. Check if first 10s audio buffer is ready on the server
            const statusStr = data.buffer_status || data.status || '';
            const isAudioReady = (
                ['ready_10s', '10s_ready', 'ready_full', 'full_ready', 'downloading_full', 'buffering_full'].includes(statusStr) ||
                (data.prebuffered_bytes && data.prebuffered_bytes >= 65536)
            );

            if (isAudioReady && !topResult._prebufferReady) {
                topResult._prebufferReady = true;
                topResult.progressiveEndpoint = data.progressive_endpoint || `/api/youtube/stream/${encodeURIComponent(topResult.id)}?progressive=1`;

                // Warm up browser media cache for the progressive endpoint
                try {
                    if (!window._topPrebufferAudio) {
                        window._topPrebufferAudio = document.createElement('audio');
                        window._topPrebufferAudio.preload = 'auto';
                        window._topPrebufferAudio.muted = true;
                        window._topPrebufferAudio.style.display = 'none';
                        document.body.appendChild(window._topPrebufferAudio);
                    }
                    if (window._topPrebufferAudio.dataset.vid !== topResult.id) {
                        window._topPrebufferAudio.dataset.vid = topResult.id;
                        window._topPrebufferAudio.src = topResult.progressiveEndpoint;
                        window._topPrebufferAudio.load();
                    }
                } catch (e) {}
            }

            // Update badge UI on the Top Result card
            const badge = document.getElementById(`prebufferBadge-${topResult.id}`);
            if (badge) {
                const hasLyrics = Array.isArray(topResult.lyrics) && topResult.lyrics.length > 0;
                if (topResult._prebufferReady && hasLyrics) {
                    badge.innerHTML = '⚡ Ready: 10s Audio &amp; Lyrics Pre-loaded';
                } else if (topResult._prebufferReady) {
                    badge.innerHTML = '⚡ Ready: First 10s Pre-buffered';
                } else if (hasLyrics) {
                    badge.innerHTML = '⚡ Lyrics Ready • Buffering 10s...';
                }
            }

            // Poll again shortly if 10s buffer or lyrics are still downloading in the background
            const needsMorePoll = (!topResult._prebufferReady || !data.lyrics_ready) && attempt < 3;
            if (needsMorePoll) {
                const delayMs = attempt === 0 ? 1100 : (attempt === 1 ? 2000 : 3200);
                setTimeout(() => {
                    prefetchTopRecommendation(topResult, searchId, attempt + 1);
                }, delayMs);
            }
        }
    } catch (err) {
        // Non-fatal background prefetch error
    }
}

/**
 * Retrieve or initialize the audio player singleton safely
 */
function getPlayer() {
    if (window.playerInstance) return window.playerInstance;
    if (typeof window.initGlobalPlayer === 'function') {
        const p = window.initGlobalPlayer();
        if (p) return p;
    }
    if (typeof HybridPlayer !== 'undefined') {
        const audio = document.getElementById('globalAudioPlayer');
        if (audio) {
            window.playerInstance = new HybridPlayer();
            return window.playerInstance;
        }
    }
    return null;
}

/**
 * Play a YouTube track live in Hybrid's bottom audio player.
 * Uses the pre-buffered 10s stream for instant startup and progressively downloads
 * the rest of the full song as playback continues.
 */
async function playLiveTrack(trackId) {
    const player = getPlayer();
    if (!player) {
        showToast('Audio player could not be initialized. Please refresh the page.', 'error');
        return;
    }

    const track = currentYtResults.find(t => t.id === trackId);
    if (!track) {
        showToast('Track not found in current search results.', 'error');
        return;
    }

    const liveId = track.is_local ? ('song_' + track.song_id) : ('yt_' + track.id);

    // If this track is currently loaded in the player, toggle play/pause
    if (player.currentTrack && (player.currentTrack.id === liveId || (track.is_local && player.currentTrack.songId === track.song_id))) {
        player.togglePlayPause();
        syncLivePlayingButtons();
        return;
    }

    // Fast path 1: if track is already stored in the local catalog / database
    if (track.is_local) {
        const songId = track.song_id;
        if (Array.isArray(track.lyrics) && track.lyrics.length > 0 && typeof player.cacheTrackLyrics === 'function') {
            player.cacheTrackLyrics(liveId, track.lyrics);
        }

        const localTrack = {
            id: liveId,
            songId: songId,
            title: track.title,
            artist: track.artist || track.channel,
            audioUrl: track.audio_url || `/api/songs/${songId}/audio`,
            coverUrl: track.thumbnail_url || `/api/songs/${songId}/cover`,
            duration: track.duration,
            album: track.album || 'Catalog',
            isLiveStream: false,
            lyrics: track.lyrics || null
        };

        const localQueue = currentYtResults.map(t => {
            if (t.is_local) {
                return {
                    id: 'song_' + t.song_id,
                    songId: t.song_id,
                    title: t.title,
                    artist: t.artist || t.channel,
                    audioUrl: t.audio_url || `/api/songs/${t.song_id}/audio`,
                    coverUrl: t.thumbnail_url || `/api/songs/${t.song_id}/cover`,
                    duration: t.duration,
                    album: t.album || 'Catalog',
                    isLiveStream: false,
                    lyrics: t.lyrics || null
                };
            }
            return {
                id: 'yt_' + t.id,
                songId: 'yt_' + t.id,
                title: t.title,
                artist: t.channel,
                audioUrl: `/api/youtube/stream/${encodeURIComponent(t.id)}?progressive=1`,
                coverUrl: t.thumbnail_url,
                duration: t.duration,
                album: 'Live Stream',
                isLiveStream: true,
                youtubeVideoId: t.id,
                lyrics: t.lyrics || null
            };
        });

        player.playTrack(localTrack, localQueue);
        showToast(`Playing "${track.title}" from library...`, 'info', 2000);
        syncLivePlayingButtons();
        fetchWithCsrf('/api/history/record', { method: 'POST', body: { song_id: songId } }).catch(() => {});
        return;
    }

    // Stop hidden prebuffer audio element if it was warming the same track
    if (window._topPrebufferAudio && window._topPrebufferAudio.dataset.vid === trackId) {
        try {
            window._topPrebufferAudio.pause();
        } catch (e) {}
    }

    // Fast path: if this track was already pre-buffered (e.g., Top Recommendation),
    // start playback immediately in 0ms from the progressive endpoint while triggering full-song download!
    if (track._prebufferReady) {
        const progressiveUrl = track.progressiveEndpoint || `/api/youtube/stream/${encodeURIComponent(trackId)}?progressive=1`;
        if (Array.isArray(track.lyrics) && track.lyrics.length > 0 && typeof player.cacheTrackLyrics === 'function') {
            player.cacheTrackLyrics(liveId, track.lyrics);
        }

        const liveTrack = {
            id: liveId,
            songId: liveId,
            title: track.title,
            artist: track.channel,
            audioUrl: progressiveUrl,
            coverUrl: track.thumbnail_url,
            duration: track.duration,
            album: 'Live Stream',
            isLiveStream: true,
            youtubeVideoId: track.id,
            lyrics: track.lyrics || null
        };

        const liveQueue = currentYtResults.map(t => ({
            id: 'yt_' + t.id,
            songId: 'yt_' + t.id,
            title: t.title,
            artist: t.channel,
            audioUrl: (t.id === track.id) ? progressiveUrl : `/api/youtube/stream/${encodeURIComponent(t.id)}?progressive=1`,
            coverUrl: t.thumbnail_url,
            duration: t.duration,
            album: 'Live Stream',
            isLiveStream: true,
            youtubeVideoId: t.id,
            lyrics: t.lyrics || null
        }));

        player.playTrack(liveTrack, liveQueue);
        showToast(`Playing "${track.title}" (pre-buffered)...`, 'info', 2200);
        syncLivePlayingButtons();

        // Trigger full-song background download so the rest of the track downloads seamlessly as play goes on
        fetchWithCsrf('/api/youtube/buffer-full', {
            method: 'POST',
            body: {
                video_id: track.id,
                title: track.title || '',
                artist: track.channel || '',
                duration: track.duration || 0
            }
        }).catch(() => {});
        return;
    }

    // Standard path for non-top tracks (or before prebuffer completes)
    setLiveButtonLoading(trackId, true);

    try {
        const res = await fetchWithCsrf('/api/youtube/stream-info', {
            method: 'POST',
            body: {
                video_id: trackId,
                title: track.title || '',
                artist: track.channel || '',
                duration: track.duration || 0
            }
        });

        if (res.ok && res.data && Array.isArray(res.data.lyrics) && res.data.lyrics.length > 0) {
            track.lyrics = res.data.lyrics;
            if (typeof player.cacheTrackLyrics === 'function') {
                player.cacheTrackLyrics(liveId, res.data.lyrics);
            }
        }

        // Prefer progressive buffered stream endpoint so the server buffers & streams the full song
        const streamUrl = (res.ok && res.data && (res.data.progressive_endpoint || res.data.stream_url))
            ? (res.data.progressive_endpoint || res.data.stream_url)
            : `/api/youtube/stream/${encodeURIComponent(trackId)}?progressive=1`;

        const liveTrack = {
            id: liveId,
            songId: liveId,
            title: track.title,
            artist: track.channel,
            audioUrl: streamUrl,
            coverUrl: track.thumbnail_url,
            duration: track.duration,
            album: 'Live Stream',
            isLiveStream: true,
            youtubeVideoId: track.id,
            lyrics: track.lyrics || null
        };

        // Construct queue containing all current search tracks for seamless next/prev playback
        const liveQueue = currentYtResults.map(t => ({
            id: 'yt_' + t.id,
            songId: 'yt_' + t.id,
            title: t.title,
            artist: t.channel,
            audioUrl: (t.id === track.id) ? streamUrl : `/api/youtube/stream/${encodeURIComponent(t.id)}?progressive=1`,
            coverUrl: t.thumbnail_url,
            duration: t.duration,
            album: 'Live Stream',
            isLiveStream: true,
            youtubeVideoId: t.id,
            lyrics: t.lyrics || null
        }));

        player.playTrack(liveTrack, liveQueue);
        showToast(`Streaming "${track.title}" live...`, 'info', 2500);
        syncLivePlayingButtons();

    } catch (err) {
        console.error('Error starting live YouTube playback:', err);
        showToast('Unable to start live stream. Please try again.', 'error');
    } finally {
        setLiveButtonLoading(trackId, false);
    }
}

function setLiveButtonLoading(trackId, isLoading) {
    liveLoadingTrackId = isLoading ? trackId : null;
    const topActionBtn = document.getElementById(`btnLiveTopAction-${trackId}`);
    const cardActionBtn = document.getElementById(`btnLiveCardAction-${trackId}`);

    if (topActionBtn) {
        if (isLoading) {
            topActionBtn.disabled = true;
            topActionBtn.innerHTML = `
                <span class="spotify-spinner-sm" style="border-top-color:#000000;"></span>
                <span>Connecting...</span>
            `;
        } else {
            topActionBtn.disabled = false;
        }
    }

    if (cardActionBtn) {
        if (isLoading) {
            cardActionBtn.disabled = true;
            cardActionBtn.innerHTML = `
                <span class="spotify-spinner-sm" style="border-top-color:#000000; width:12px; height:12px;"></span>
                <span>Loading...</span>
            `;
        } else {
            cardActionBtn.disabled = false;
        }
    }
}

/**
 * Synchronize play/pause icons on cards with playerInstance playback state
 */
function syncLivePlayingButtons() {
    const player = getPlayer();
    if (!player) return;

    const currentTrack = player.currentTrack;
    const isPlaying = player.isPlaying && player.audio && !player.audio.paused;
    const currentLiveId = currentTrack ? currentTrack.id : null;

    currentYtResults.forEach(track => {
        const isThisTrack = track.is_local
            ? (currentLiveId === 'song_' + track.song_id || (player.currentTrack && player.currentTrack.songId === track.song_id))
            : (currentLiveId === 'yt_' + track.id);
        const activePlaying = isThisTrack && isPlaying;
        const playActionLabel = track.is_local ? 'Play' : 'Play Live';

        // Top Result Card
        const topCard = document.getElementById(`topCard-${track.id}`);
        const topActionBtn = document.getElementById(`btnLiveTopAction-${track.id}`);
        const topPlayBtn = document.getElementById(`btnLiveTopPlay-${track.id}`);

        if (topCard) {
            topCard.classList.toggle('is-playing', activePlaying);
        }

        if (topActionBtn && liveLoadingTrackId !== track.id) {
            topActionBtn.classList.toggle('is-playing', activePlaying);
            if (activePlaying) {
                topActionBtn.innerHTML = `
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                        <rect x="6" y="4" width="4" height="16"></rect>
                        <rect x="14" y="4" width="4" height="16"></rect>
                    </svg>
                    <span>Pause</span>
                `;
            } else {
                topActionBtn.innerHTML = `
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor">
                        <polygon points="6 4 20 12 6 20 6 4"></polygon>
                    </svg>
                    <span>${isThisTrack ? 'Resume' : playActionLabel}</span>
                `;
            }
        }

        if (topPlayBtn) {
            topPlayBtn.innerHTML = activePlaying
                ? `<svg width="22" height="22" viewBox="0 0 24 24" fill="#000000"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>`
                : `<svg width="22" height="22" viewBox="0 0 24 24" fill="#000000"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg>`;
        }

        // Song Rows
        const songRow = document.getElementById(`songRow-${track.id}`);
        const rowPlayBtn = document.getElementById(`btnLiveRow-${track.id}`);

        if (songRow) {
            songRow.classList.toggle('is-playing', activePlaying);
        }

        if (rowPlayBtn) {
            rowPlayBtn.innerHTML = activePlaying
                ? `<svg width="12" height="12" viewBox="0 0 24 24" fill="#000000"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>`
                : `<svg width="12" height="12" viewBox="0 0 24 24" fill="#000000"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg>`;
        }

        // More Cards
        const cardActionBtn = document.getElementById(`btnLiveCardAction-${track.id}`);
        const cardPlayBtn = document.getElementById(`btnLiveCardPlay-${track.id}`);

        if (cardActionBtn && liveLoadingTrackId !== track.id) {
            cardActionBtn.classList.toggle('is-playing', activePlaying);
            cardActionBtn.innerHTML = activePlaying
                ? `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg><span>Pause</span>`
                : `<svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg><span>${isThisTrack ? 'Resume' : playActionLabel}</span>`;
        }

        if (cardPlayBtn) {
            cardPlayBtn.innerHTML = activePlaying
                ? `<svg width="18" height="18" viewBox="0 0 24 24" fill="#000000"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>`
                : `<svg width="18" height="18" viewBox="0 0 24 24" fill="#000000"><polygon points="6 4 20 12 6 20 6 4"></polygon></svg>`;
        }
    });
}

/**
 * Handle track download and database saving to My Songs + optional Playlist
 */
async function saveYoutubeTrack(url, trackId, buttonElement) {
    if (!url) {
        showToast('Invalid YouTube track URL.', 'error');
        return;
    }

    const playlistId = null;

    // Save initial button HTML & disable
    const originalHtml = buttonElement.innerHTML;
    buttonElement.disabled = true;
    buttonElement.classList.add('saving');
    buttonElement.innerHTML = `
        <span class="spotify-spinner-sm"></span>
        <span style="font-size:0.85rem;">Saving...</span>
    `;

    // Also update any matching buttons for this track
    updateSiblingButtons(trackId, true);

    try {
        const res = await fetchWithCsrf('/api/youtube/save', {
            method: 'POST',
            body: {
                url: url,
                playlist_id: playlistId
            }
        });

        if (res.ok && res.data && res.data.success) {
            // Cache the permanently downloaded lyrics on the client so saved songs never pull in realtime
            if (res.data.song) {
                const savedSong = res.data.song;
                let savedLyrics = savedSong.parsed_lyrics || savedSong.lyrics;
                if (typeof savedLyrics === 'string' && savedLyrics.trim().startsWith('[')) {
                    try {
                        savedLyrics = JSON.parse(savedLyrics);
                    } catch (e) {}
                }
                if (Array.isArray(savedLyrics) && savedLyrics.length > 0) {
                    const player = getPlayer();
                    if (player && typeof player.cacheTrackLyrics === 'function') {
                        if (savedSong.id) player.cacheTrackLyrics(`song_${savedSong.id}`, savedLyrics);
                        if (trackId) player.cacheTrackLyrics(`yt_${trackId}`, savedLyrics);
                    }
                }
            }

            buttonElement.classList.remove('saving');
            buttonElement.classList.add('saved');
            buttonElement.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#00f0ff" stroke-width="2.5">
                    <polyline points="20 6 9 17 4 12"></polyline>
                </svg>
                <span style="color:#00f0ff; font-weight:700;">Saved</span>
            `;
            showToast(res.data.message || 'Track and synced lyrics saved to library!', 'success');
            markSiblingButtonsSaved(trackId);
        } else {
            buttonElement.disabled = false;
            buttonElement.classList.remove('saving');
            buttonElement.innerHTML = originalHtml;
            updateSiblingButtons(trackId, false, originalHtml);
            const errorMsg = (res.data && res.data.error) || 'Failed to save track.';
            showToast(errorMsg, 'error');
        }
    } catch (err) {
        buttonElement.disabled = false;
        buttonElement.classList.remove('saving');
        buttonElement.innerHTML = originalHtml;
        updateSiblingButtons(trackId, false, originalHtml);
        showToast('Network error while saving track. Check connection.', 'error');
    }
}

function updateSiblingButtons(trackId, isSaving, originalHtml) {
    const ids = [`btnSave-${trackId}`, `btnSaveRow-${trackId}`, `btnSaveCard-${trackId}`];
    ids.forEach(btnId => {
        const b = document.getElementById(btnId);
        if (b) {
            b.disabled = isSaving;
            if (isSaving) {
                b.classList.add('saving');
            } else {
                b.classList.remove('saving');
                if (originalHtml) b.innerHTML = originalHtml;
            }
        }
    });
}

function markSiblingButtonsSaved(trackId) {
    const ids = [`btnSave-${trackId}`, `btnSaveRow-${trackId}`, `btnSaveCard-${trackId}`];
    ids.forEach(btnId => {
        const b = document.getElementById(btnId);
        if (b) {
            b.disabled = true;
            b.classList.remove('saving');
            b.classList.add('saved');
            b.innerHTML = `
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#00f0ff" stroke-width="2.5">
                    <polyline points="20 6 9 17 4 12"></polyline>
                </svg>
                <span style="color:#00f0ff; font-weight:700;">Saved</span>
            `;
        }
    });
}

let currentTrackForPlaylist = null;

function openAddToPlaylistModal(trackId) {
    const track = currentYtResults.find(t => t.id === trackId);
    if (!track) return;
    currentTrackForPlaylist = track;

    const infoEl = document.getElementById('addToPlaylistSongInfo');
    if (infoEl) {
        infoEl.textContent = `${track.title} • ${track.channel || track.artist || ''}`;
    }

    const modal = document.getElementById('addToPlaylistModal');
    if (modal) {
        modal.style.display = 'flex';
        modal.classList.add('show');
        const input = document.getElementById('newPlaylistInput');
        if (input) {
            input.value = '';
            setTimeout(() => input.focus(), 80);
        }
    }
}

function closeAddToPlaylistModal() {
    const modal = document.getElementById('addToPlaylistModal');
    if (modal) {
        modal.style.display = 'none';
        modal.classList.remove('show');
    }
    currentTrackForPlaylist = null;
}

async function selectPlaylistForSong(playlistId, playlistName) {
    if (!currentTrackForPlaylist) return;
    const track = currentTrackForPlaylist;

    // Fast path: if track is already cataloged and has a local song_id
    if (track.is_local && track.song_id) {
        try {
            const res = await fetchWithCsrf(`/api/playlists/${playlistId}/songs`, {
                method: 'POST',
                body: { song_id: track.song_id }
            });
            if (res.ok && res.data && res.data.success) {
                showToast(`Added "${track.title}" to "${playlistName}"!`, 'success');
                closeAddToPlaylistModal();
            } else if (res.status === 409 || (res.data && res.data.error && res.data.error.includes('already'))) {
                showToast(`"${track.title}" is already in "${playlistName}".`, 'info');
                closeAddToPlaylistModal();
            } else {
                showToast((res.data && res.data.error) || 'Failed to add to playlist.', 'error');
            }
        } catch (e) {
            showToast('Network error adding to playlist.', 'error');
        }
        return;
    }

    // Standard path for YouTube tracks: download and attach directly to the playlist
    try {
        showToast(`Adding "${track.title}" to "${playlistName}"...`, 'info', 2000);
        const res = await fetchWithCsrf('/api/youtube/save', {
            method: 'POST',
            body: {
                url: track.url,
                playlist_id: playlistId
            }
        });
        if (res.ok && res.data && res.data.success) {
            showToast(res.data.message || `Added "${track.title}" to "${playlistName}"!`, 'success');
            if (res.data.song && res.data.song.id) {
                track.is_local = true;
                track.song_id = res.data.song.id;
            }
            closeAddToPlaylistModal();
        } else {
            showToast((res.data && res.data.error) || 'Failed to save to playlist.', 'error');
        }
    } catch (e) {
        showToast('Network error saving to playlist.', 'error');
    }
}

async function createAndAddToPlaylist() {
    const input = document.getElementById('newPlaylistInput');
    const name = input ? input.value.trim() : '';
    if (!name) {
        showToast('Please enter a playlist name.', 'warning');
        return;
    }

    try {
        const res = await fetchWithCsrf('/api/playlists', {
            method: 'POST',
            body: { name: name }
        });
        if (res.ok && res.data && res.data.success && res.data.playlist) {
            const newPl = res.data.playlist;
            await selectPlaylistForSong(newPl.id, newPl.name);
        } else {
            showToast((res.data && res.data.error) || 'Failed to create playlist.', 'error');
        }
    } catch (e) {
        showToast('Network error creating playlist.', 'error');
    }
}

// Global exposure & lifecycle listeners
window.initYoutubeSearch = initYoutubeSearch;
window.handleYoutubeSearch = handleYoutubeSearch;
window.clearSearch = clearSearch;
window.triggerGenreSearch = triggerGenreSearch;
window.playLiveTrack = playLiveTrack;
window.saveYoutubeTrack = saveYoutubeTrack;
window.syncLivePlayingButtons = syncLivePlayingButtons;
window.openAddToPlaylistModal = openAddToPlaylistModal;
window.closeAddToPlaylistModal = closeAddToPlaylistModal;
window.selectPlaylistForSong = selectPlaylistForSong;
window.createAndAddToPlaylist = createAndAddToPlaylist;

document.addEventListener('DOMContentLoaded', initYoutubeSearch);
document.addEventListener('page:navigated', initYoutubeSearch);
