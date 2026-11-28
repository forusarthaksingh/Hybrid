/**
 * Hybrid Music Listener - Audio Player Engine
 * Full HTML5 Audio controller with queue management, seeking, volume, and playback persistence.
 */

class HybridPlayer {
    constructor() {
        this.audio = document.getElementById('globalAudioPlayer');
        if (!this.audio) return;

        this.currentTrack = null;
        this.queue = [];
        this.originalQueue = [];
        this.userQueue = []; // Spotify Priority Queue: temporary list sitting on top of current playlist
        this.isPlayingFromUserQueue = false;
        this.currentIndex = -1;
        this.isPlaying = false;
        this.isBuffering = false;
        this.isShuffle = false;
        this.isRepeat = false;
        this.previousVolume = 0.8;

        // Synced lyrics state & persistent client cache (so saved/prefetched songs never re-fetch in realtime)
        this.currentLyrics = [];
        this.activeLyricIndex = -1;
        this.lyricsLoadingTrackKey = null;
        this.clientLyricsCache = this.loadClientLyricsCache();

        this.initDOMElements();
        this.attachEventListeners();
        this.restoreState();
    }

    unlockAudio() {
        if (!this.audio) return;
        // Prime audio element during user gesture so browsers allow playback after async operations
        try {
            if (this.audio.paused && !this.audio.src) {
                this.audio.src = 'data:audio/wav;base64,UklGRigAAABXQVZFZm10IBIAAAABAAEARKwAAIhYAQACABAAAABkYXRhAgAAAAEA';
                const p = this.audio.play();
                if (p !== undefined) {
                    p.then(() => {
                        this.audio.pause();
                        this.audio.currentTime = 0;
                    }).catch(() => {});
                }
            }
        } catch (e) {}
    }

    initDOMElements() {
        // Player UI elements
        this.playerBar = document.getElementById('musicPlayerBar');
        this.titleEl = document.getElementById('playerTitle');
        this.artistEl = document.getElementById('playerArtist');
        this.artworkEl = document.getElementById('playerArtwork');
        
        // Control buttons
        this.btnPlayPause = document.getElementById('btnPlayPause');
        this.playIcon = document.getElementById('playIcon');
        this.pauseIcon = document.getElementById('pauseIcon');
        this.bufferingSpinner = document.getElementById('bufferingSpinner');
        this.btnPrev = document.getElementById('btnPrev');
        this.btnNext = document.getElementById('btnNext');
        this.btnSeekBack10 = document.getElementById('btnSeekBack10');
        this.btnSeekForward10 = document.getElementById('btnSeekForward10');
        this.btnShuffle = document.getElementById('btnShuffle');
        this.btnRepeat = document.getElementById('btnRepeat');

        // Scrubber
        this.currentTimeLabel = document.getElementById('currentTimeLabel');
        this.durationLabel = document.getElementById('durationLabel');
        this.progressBar = document.getElementById('progressBar');
        this.seekSlider = document.getElementById('seekSlider');

        // Volume & Queue
        this.volumeSlider = document.getElementById('volumeSlider');
        this.btnMute = document.getElementById('btnMute');
        this.volHighIcon = document.getElementById('volumeHighIcon');
        this.volMuteIcon = document.getElementById('volumeMuteIcon');
        this.btnQueueToggle = document.getElementById('btnQueueToggle');
        this.queueBadge = document.getElementById('queueBadge');
        this.queueDrawer = document.getElementById('queueDrawer');
        this.btnCloseQueue = document.getElementById('btnCloseQueue');
        this.queueItemsList = document.getElementById('queueItemsList');

        // Synced Lyrics Panel
        this.btnLyricsToggle = document.getElementById('btnLyricsToggle');
        this.lyricsAvailDot = document.getElementById('lyricsAvailDot');
        this.lyricsPanel = document.getElementById('lyricsPanel');
        this.btnCloseLyrics = document.getElementById('btnCloseLyrics');
        this.lyricsArtwork = document.getElementById('lyricsArtwork');
        this.lyricsSongTitle = document.getElementById('lyricsSongTitle');
        this.lyricsSongArtist = document.getElementById('lyricsSongArtist');
        this.lyricsScrollStage = document.getElementById('lyricsScrollStage');
        this.lyricsLinesContainer = document.getElementById('lyricsLinesContainer');

        // Buffering indicator (separate badge hidden in favor of inline button spinner)
        this.bufferingBadge = document.getElementById('playerBufferingBadge');
    }

    attachEventListeners() {
        // Audio element events
        this.audio.addEventListener('timeupdate', () => this.onTimeUpdate());
        this.audio.addEventListener('seeked', () => {
            this.setBuffering(false);
            this.syncLyricsToTime(this.audio.currentTime || 0, true);
        });
        this.audio.addEventListener('loadedmetadata', () => this.onLoadedMetadata());
        this.audio.addEventListener('ended', () => this.onTrackEnded());
        this.audio.addEventListener('play', () => {
            this.setPlayState(true);
            this.sendHeartbeat();
        });
        this.audio.addEventListener('pause', () => {
            this.setPlayState(false);
            this.setBuffering(false);
        });
        this.audio.addEventListener('error', (e) => {
            this.setBuffering(false);
            this.onAudioError(e);
        });

        // Buffering listeners: display spinner inside play/pause button
        this.audio.addEventListener('waiting', () => this.setBuffering(true));
        this.audio.addEventListener('seeking', () => this.setBuffering(true));
        this.audio.addEventListener('playing', () => this.setBuffering(false));
        this.audio.addEventListener('canplay', () => this.setBuffering(false));
        this.audio.addEventListener('canplaythrough', () => this.setBuffering(false));

        // Telemetry Heartbeat (for Live Stream Monitoring)
        this.lastHeartbeatTime = 0;
        this.audio.addEventListener('timeupdate', () => {
            const now = Date.now();
            if (now - this.lastHeartbeatTime > 10000 && this.currentTrack && !this.audio.paused) {
                this.lastHeartbeatTime = now;
                this.sendHeartbeat();
            }
        });

        // Player Controls
        if (this.btnPlayPause) this.btnPlayPause.addEventListener('click', () => this.togglePlayPause());
        if (this.btnNext) this.btnNext.addEventListener('click', () => this.playNext());
        if (this.btnPrev) this.btnPrev.addEventListener('click', () => this.playPrevious());
        if (this.btnSeekBack10) this.btnSeekBack10.addEventListener('click', () => this.seekRelative(-10));
        if (this.btnSeekForward10) this.btnSeekForward10.addEventListener('click', () => this.seekRelative(10));

        if (this.btnShuffle) {
            this.btnShuffle.addEventListener('click', () => this.toggleShuffle());
        }

        if (this.btnRepeat) {
            this.btnRepeat.addEventListener('click', () => this.toggleRepeat());
        }

        // Seeking
        if (this.seekSlider) {
            this.seekSlider.addEventListener('input', (e) => {
                if (this.audio.duration) {
                    const seekTo = (e.target.value / 100) * this.audio.duration;
                    this.currentTimeLabel.textContent = this.formatTime(seekTo);
                    this.progressBar.style.width = `${e.target.value}%`;
                }
            });

            this.seekSlider.addEventListener('change', (e) => {
                if (this.audio.duration) {
                    const seekTo = (e.target.value / 100) * this.audio.duration;
                    this.audio.currentTime = seekTo;
                    this.syncLyricsToTime(seekTo, true);
                }
            });
        }

        // Volume
        if (this.volumeSlider) {
            this.volumeSlider.addEventListener('input', (e) => {
                this.setVolume(parseFloat(e.target.value));
            });
        }

        if (this.btnMute) {
            this.btnMute.addEventListener('click', () => {
                if (this.audio.volume > 0) {
                    this.previousVolume = this.audio.volume;
                    this.setVolume(0);
                } else {
                    this.setVolume(this.previousVolume || 0.8);
                }
            });
        }

        // Queue Drawer
        if (this.btnQueueToggle && this.queueDrawer) {
            this.btnQueueToggle.addEventListener('click', () => {
                this.queueDrawer.classList.toggle('open');
            });
        }

        if (this.btnCloseQueue && this.queueDrawer) {
            this.btnCloseQueue.addEventListener('click', () => {
                this.queueDrawer.classList.remove('open');
            });
        }

        // Synced Lyrics Panel
        if (this.btnLyricsToggle && this.lyricsPanel) {
            this.btnLyricsToggle.addEventListener('click', () => {
                this.toggleLyricsPanel();
            });
        }

        if (this.btnCloseLyrics && this.lyricsPanel) {
            this.btnCloseLyrics.addEventListener('click', () => {
                this.closeLyricsPanel();
            });
        }

        const backdrop = document.getElementById('lyricsPanelBackdrop');
        if (backdrop) {
            backdrop.addEventListener('click', () => {
                this.closeLyricsPanel();
            });
        }

        // Initialize OS and browser Media Session action handlers (for hardware media/function keys)
        this.initMediaSession();

        // Keyboard Shortcuts and Hardware Media Keys
        document.addEventListener('keydown', (e) => {
            // Hardware media keys dispatched as keydown events
            if (e.code === 'MediaTrackNext' || e.key === 'MediaTrackNext') {
                e.preventDefault();
                this.playNext();
                return;
            }
            if (e.code === 'MediaTrackPrevious' || e.key === 'MediaTrackPrevious') {
                e.preventDefault();
                this.playPrevious();
                return;
            }
            if (e.code === 'MediaPlayPause' || e.key === 'MediaPlayPause') {
                e.preventDefault();
                this.togglePlayPause();
                return;
            }
            if (e.code === 'MediaStop' || e.key === 'MediaStop') {
                e.preventDefault();
                if (this.audio) {
                    this.audio.pause();
                    this.audio.currentTime = 0;
                }
                return;
            }

            if (e.key === 'Escape' && this.lyricsPanel && this.lyricsPanel.classList.contains('open')) {
                this.closeLyricsPanel();
                return;
            }

            // Ignore keystrokes when user is typing in form inputs
            if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;

            if (e.code === 'Space') {
                e.preventDefault();
                this.togglePlayPause();
            } else if (e.code === 'ArrowRight' && e.shiftKey) {
                e.preventDefault();
                this.playNext();
            } else if (e.code === 'ArrowLeft' && e.shiftKey) {
                e.preventDefault();
                this.playPrevious();
            } else if ((e.key === 'l' || e.key === 'L') && !e.ctrlKey && !e.altKey && !e.metaKey) {
                e.preventDefault();
                this.toggleLyricsPanel();
            }
        });
    }

    initMediaSession() {
        if (!('mediaSession' in navigator)) return;

        const actionHandlers = [
            ['play', () => {
                if (this.audio && this.currentTrack) {
                    this.audio.play().catch(console.error);
                } else if (this.queue.length > 0) {
                    this.playTrack(this.queue[0]);
                }
            }],
            ['pause', () => {
                if (this.audio) this.audio.pause();
            }],
            ['previoustrack', () => {
                this.playPrevious();
            }],
            ['nexttrack', () => {
                this.playNext();
            }],
            ['seekto', (details) => {
                if (details.seekTime !== undefined && this.audio && this.audio.duration) {
                    this.audio.currentTime = details.seekTime;
                }
            }],
            ['seekbackward', (details) => {
                if (this.audio) {
                    const skip = details.seekOffset || 10;
                    this.audio.currentTime = Math.max(0, this.audio.currentTime - skip);
                }
            }],
            ['seekforward', (details) => {
                if (this.audio) {
                    const skip = details.seekOffset || 10;
                    this.audio.currentTime = Math.min(this.audio.duration || 0, this.audio.currentTime + skip);
                }
            }],
            ['stop', () => {
                if (this.audio) {
                    this.audio.pause();
                    this.audio.currentTime = 0;
                }
            }]
        ];

        for (const [action, handler] of actionHandlers) {
            try {
                navigator.mediaSession.setActionHandler(action, handler);
            } catch (err) {
                // Some actions may not be supported in certain browsers
            }
        }
    }

    toggleShuffle() {
        this.isShuffle = !this.isShuffle;
        if (this.btnShuffle) {
            this.btnShuffle.classList.toggle('active', this.isShuffle);
        }

        if (this.isShuffle) {
            this.enableShuffle();
            showToast('Shuffle enabled: songs will play without repeating', 'info', 2000);
        } else {
            this.disableShuffle();
            showToast('Shuffle disabled: normal playlist order restored', 'info', 2000);
        }
        this.saveState();
    }

    enableShuffle() {
        if (!this.queue || this.queue.length <= 1) return;

        if (!this.originalQueue || this.originalQueue.length === 0) {
            this.originalQueue = [...this.queue];
        }

        const current = this.currentTrack || (this.currentIndex >= 0 ? this.queue[this.currentIndex] : this.queue[0]);

        // Separate the currently playing song from the rest of the playlist
        let currentFound = false;
        const remaining = [];
        for (const t of this.originalQueue) {
            if (!currentFound && current && t.id === current.id) {
                currentFound = true;
            } else {
                remaining.push(t);
            }
        }

        // Shuffle remaining songs so each plays exactly once without repeating
        const shuffledRemaining = this.shuffleArray(remaining);
        this.queue = current ? [current, ...shuffledRemaining] : shuffledRemaining;
        this.currentIndex = 0;
        this.updateQueueUI();
    }

    disableShuffle() {
        if (!this.originalQueue || this.originalQueue.length === 0) return;

        const current = this.currentTrack || (this.currentIndex >= 0 ? this.queue[this.currentIndex] : null);
        this.queue = [...this.originalQueue];

        if (current) {
            const idx = this.queue.findIndex(t => t.id === current.id);
            this.currentIndex = idx !== -1 ? idx : 0;
        } else {
            this.currentIndex = 0;
        }
        this.updateQueueUI();
    }

    toggleRepeat() {
        this.isRepeat = !this.isRepeat;
        if (this.btnRepeat) {
            this.btnRepeat.classList.toggle('active', this.isRepeat);
        }
        showToast(this.isRepeat ? 'Repeat track enabled' : 'Repeat disabled', 'info', 2000);
        this.saveState();
    }

    shuffleArray(array) {
        const arr = [...array];
        for (let i = arr.length - 1; i > 0; i--) {
            const j = Math.floor(Math.random() * (i + 1));
            [arr[i], arr[j]] = [arr[j], arr[i]];
        }
        return arr;
    }

    startNewShuffleCycle() {
        const pool = (this.originalQueue && this.originalQueue.length > 0)
            ? this.originalQueue
            : this.queue;

        if (!pool || pool.length <= 1) {
            this.currentIndex = 0;
            return;
        }

        const lastPlayedId = this.currentTrack ? this.currentTrack.id : null;
        let newShuffled = this.shuffleArray(pool);

        // Ensure the first song of the new cycle does not duplicate the song that just finished
        if (newShuffled.length > 1 && lastPlayedId && newShuffled[0].id === lastPlayedId) {
            const swapIdx = 1 + Math.floor(Math.random() * (newShuffled.length - 1));
            [newShuffled[0], newShuffled[swapIdx]] = [newShuffled[swapIdx], newShuffled[0]];
        }

        this.queue = newShuffled;
        this.currentIndex = 0;
        this.updateQueueUI();
    }

    playTrack(track, queueList = null, fromUserQueue = false) {
        if (!track || !track.audioUrl) return;

        this.isPlayingFromUserQueue = !!fromUserQueue;

        if (queueList && Array.isArray(queueList)) {
            this.originalQueue = [...queueList];
            if (this.isShuffle && this.originalQueue.length > 1) {
                // When shuffle is active, start from the selected track and shuffle all others without repeating
                let currentFound = false;
                const remaining = [];
                for (const t of this.originalQueue) {
                    if (!currentFound && t.id === track.id) {
                        currentFound = true;
                    } else {
                        remaining.push(t);
                    }
                }
                const shuffledRemaining = this.shuffleArray(remaining);
                this.queue = [track, ...shuffledRemaining];
                this.currentIndex = 0;
            } else {
                this.queue = [...queueList];
                this.currentIndex = this.queue.findIndex(t => t.id === track.id);
                if (this.currentIndex === -1) {
                    this.queue.unshift(track);
                    this.currentIndex = 0;
                }
            }
        } else if (!fromUserQueue) {
            // Track transition within current queue (playNext, playPrevious, or queue drawer click)
            if (this.currentIndex >= 0 && this.currentIndex < this.queue.length && this.queue[this.currentIndex].id === track.id) {
                // Already pointing to correct track index
            } else {
                const existingIdx = this.queue.findIndex(t => t.id === track.id);
                if (existingIdx !== -1) {
                    this.currentIndex = existingIdx;
                } else {
                    this.queue.push(track);
                    if (this.originalQueue && !this.originalQueue.some(t => t.id === track.id)) {
                        this.originalQueue.push(track);
                    }
                    this.currentIndex = this.queue.length - 1;
                }
            }
        }

        this.currentTrack = track;
        try { this.updatePlayerUI(track); } catch (e) { console.debug('Player UI update:', e); }
        try { this.updateQueueUI(); } catch (e) { console.debug('Queue UI update:', e); }
        try { this.loadLyricsForTrack(track); } catch (e) { console.debug('Lyrics update:', e); }

        this.setBuffering(true);
        this.audio.src = track.audioUrl;
        const playPromise = this.audio.play();
        if (playPromise !== undefined) {
            playPromise.then(() => {
                this.setBuffering(false);
                this.setPlayState(true);
                const sId = track.songId || (typeof track.id === 'number' ? track.id : (typeof track.id === 'string' && track.id.startsWith('song_') ? parseInt(track.id.replace('song_', ''), 10) : null));
                if (sId && typeof fetchWithCsrf === 'function') {
                    fetchWithCsrf('/api/history/record', { method: 'POST', body: { song_id: sId } }).catch(() => {});
                }
            }).catch(err => {
                console.warn('Playback initiation error (autoplay restriction):', err);
                this.setBuffering(false);
                this.setPlayState(false);
            });
        }

        this.saveState();
    }

    togglePlayPause() {
        if (!this.currentTrack) {
            if (this.userQueue && this.userQueue.length > 0) {
                const nextTrack = this.userQueue.shift();
                this.playTrack(nextTrack, null, true);
                return;
            }
            if (this.queue && this.queue.length > 0) {
                this.playTrack(this.queue[0]);
                return;
            }
            // Auto-play the first available song from the current page view
            const firstRow = document.querySelector('.track-row[data-audio-url]');
            if (firstRow && typeof playSongFromElement === 'function') {
                playSongFromElement(firstRow);
                return;
            }
            if (typeof showToast === 'function') {
                showToast('Select a track to start playback.', 'info');
            }
            return;
        }

        if (this.audio.paused) {
            this.audio.play().catch(console.error);
        } else {
            this.audio.pause();
        }
    }

    playNext() {
        if (this.isRepeat && this.currentTrack) {
            this.audio.currentTime = 0;
            this.audio.play().catch(console.error);
            return;
        }

        // Spotify priority queue: temporary tracks play right after current finishes
        if (this.userQueue && this.userQueue.length > 0) {
            const nextTrack = this.userQueue.shift();
            this.playTrack(nextTrack, null, true);
            return;
        }

        this.isPlayingFromUserQueue = false;

        if (this.queue.length === 0) return;

        if (this.isShuffle) {
            if (this.currentIndex >= this.queue.length - 1) {
                // All songs in the playlist have been played once! Start new cycle
                this.startNewShuffleCycle();
            } else {
                this.currentIndex++;
            }
        } else {
            this.currentIndex = (this.currentIndex + 1) % this.queue.length;
        }

        const nextTrack = this.queue[this.currentIndex];
        if (nextTrack) {
            this.playTrack(nextTrack);
        }
    }

    playPrevious() {
        if (this.queue.length === 0) return;

        // If played more than 3 seconds, restart current track
        if (this.audio.currentTime > 3) {
            this.audio.currentTime = 0;
            return;
        }

        if (this.isShuffle) {
            if (this.currentIndex > 0) {
                this.currentIndex--;
            } else {
                this.currentIndex = this.queue.length - 1;
            }
        } else {
            this.currentIndex = (this.currentIndex - 1 + this.queue.length) % this.queue.length;
        }

        const prevTrack = this.queue[this.currentIndex];
        if (prevTrack) {
            this.playTrack(prevTrack);
        }
    }

    seekRelative(seconds) {
        if (!this.audio || !this.currentTrack) return;
        const duration = this.audio.duration || 0;
        const current = this.audio.currentTime || 0;
        const target = Math.max(0, Math.min(duration, current + seconds));
        this.audio.currentTime = target;
        this.onTimeUpdate();
        const dir = seconds > 0 ? `+${seconds}s` : `${seconds}s`;
        showToast(`Seek ${dir}`, 'info', 800);
    }

    setBuffering(buffering) {
        this.isBuffering = !!buffering;
        if (this.bufferingBadge) {
            this.bufferingBadge.style.display = 'none';
        }
        if (this.bufferingSpinner && this.playIcon && this.pauseIcon) {
            if (this.isBuffering && this.currentTrack) {
                this.bufferingSpinner.style.display = 'block';
                this.playIcon.style.display = 'none';
                this.pauseIcon.style.display = 'none';
            } else {
                this.bufferingSpinner.style.display = 'none';
                if (this.isPlaying) {
                    this.pauseIcon.style.display = 'block';
                    this.playIcon.style.display = 'none';
                } else {
                    this.playIcon.style.display = 'block';
                    this.pauseIcon.style.display = 'none';
                }
            }
        }
    }

    addToQueue(track) {
        if (!track || !track.audioUrl) return;
        this.userQueue.push(track);
        if (!this.currentTrack) {
            const first = this.userQueue.shift();
            this.playTrack(first, null, true);
        } else {
            this.updateQueueUI();
            this.saveState();
        }
    }

    clearUserQueue() {
        this.userQueue = [];
        this.updateQueueUI();
        this.saveState();
        showToast('Playback queue cleared.', 'info');
    }

    removeFromUserQueue(index) {
        if (index < 0 || index >= this.userQueue.length) return;
        const removed = this.userQueue.splice(index, 1)[0];
        this.updateQueueUI();
        this.saveState();
        if (removed) {
            showToast(`Removed "${removed.title}" from queue.`, 'info', 1500);
        }
    }

    playFromUserQueue(index) {
        if (index < 0 || index >= this.userQueue.length) return;
        const track = this.userQueue.splice(index, 1)[0];
        if (track) {
            this.playTrack(track, null, true);
        }
    }

    setVolume(val) {
        val = Math.max(0, Math.min(1, val));
        this.audio.volume = val;
        if (this.volumeSlider) this.volumeSlider.value = val;

        if (this.volHighIcon && this.volMuteIcon) {
            if (val === 0) {
                this.volHighIcon.style.display = 'none';
                this.volMuteIcon.style.display = 'block';
            } else {
                this.volHighIcon.style.display = 'block';
                this.volMuteIcon.style.display = 'none';
            }
        }
        this.saveState();
    }

    onTimeUpdate() {
        if (!this.audio.duration) return;
        const current = this.audio.currentTime;
        const total = this.audio.duration;
        const percent = (current / total) * 100;

        if (this.progressBar) this.progressBar.style.width = `${percent}%`;
        if (this.playerBar) this.playerBar.style.setProperty('--track-progress-pct', `${percent}%`);
        if (this.seekSlider && !this.seekSlider.matches(':active')) {
            this.seekSlider.value = percent;
        }
        if (this.currentTimeLabel) this.currentTimeLabel.textContent = this.formatTime(current);

        // Synchronize active lyric line with current song timestamp
        this.syncLyricsToTime(current);

        // Progressive full-song download: once playback of a live track is underway (past 1.5s),
        // ensure the rest of the full song is downloading in the background.
        if (this.currentTrack && this.currentTrack.isLiveStream && current >= 1.5 && !this.currentTrack._fullDownloadTriggered) {
            this.currentTrack._fullDownloadTriggered = true;
            const vid = this.currentTrack.youtubeVideoId ||
                (this.currentTrack.id ? String(this.currentTrack.id).replace(/^yt_/, '') : null);
            if (vid) {
                fetch('/api/youtube/buffer-full', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    credentials: 'same-origin',
                    body: JSON.stringify({
                        video_id: vid,
                        title: this.currentTrack.title || '',
                        artist: this.currentTrack.artist || '',
                        duration: this.currentTrack.duration || 0
                    })
                }).catch(() => {});
            }
        }

        if ('mediaSession' in navigator && 'setPositionState' in navigator.mediaSession) {
            try {
                navigator.mediaSession.setPositionState({
                    duration: total,
                    playbackRate: this.audio.playbackRate || 1,
                    position: Math.min(current, total)
                });
            } catch (err) {
                // Ignore transient position state errors
            }
        }
    }

    sendHeartbeat() {
        if (!this.currentTrack || !this.audio) return;
        const start = performance.now();
        if (typeof fetchWithCsrf === 'function') {
            fetchWithCsrf('/api/player/heartbeat', {
                method: 'POST',
                body: {
                    song_id: this.currentTrack.id || 0,
                    title: this.currentTrack.title || 'Untitled',
                    artist: this.currentTrack.artist || 'Unknown Artist',
                    current_time: this.audio.currentTime || 0,
                    duration: this.audio.duration || 0,
                    queue_length: this.queue ? this.queue.length : 0,
                    latency_ms: Math.round(performance.now() - start)
                }
            }).catch(() => {});
        }
    }

    onLoadedMetadata() {
        if (this.durationLabel && this.audio.duration) {
            this.durationLabel.textContent = this.formatTime(this.audio.duration);
        }
    }

    onTrackEnded() {
        this.playNext();
    }

    onAudioError(e) {
        console.error('Audio streaming error:', e);
        if (this.currentTrack && this.currentTrack.isLiveStream && !this.currentTrack._hasRetriedProxy) {
            this.currentTrack._hasRetriedProxy = true;
            const vid = this.currentTrack.youtubeVideoId ||
                (this.currentTrack.id ? String(this.currentTrack.id).replace(/^yt_/, '') : null);
            if (vid) {
                console.log(`Live stream playback failed on current URL, retrying via progressive proxy for ${vid}...`);
                this.audio.src = `/api/youtube/stream/${encodeURIComponent(vid)}?progressive=1`;
                this.audio.play().then(() => {
                    this.setPlayState(true);
                }).catch(err => {
                    console.warn('Progressive proxy retry play failed:', err);
                });
                return;
            }
        }
        showToast('Playback error: Unable to load audio stream.', 'error');
        this.setPlayState(false);
    }

    setPlayState(playing) {
        this.isPlaying = playing;
        if (!this.isBuffering) {
            if (this.playIcon && this.pauseIcon) {
                this.playIcon.style.display = playing ? 'none' : 'block';
                this.pauseIcon.style.display = playing ? 'block' : 'none';
            }
            if (this.bufferingSpinner) {
                this.bufferingSpinner.style.display = 'none';
            }
        }
        if ('mediaSession' in navigator) {
            navigator.mediaSession.playbackState = playing ? 'playing' : 'paused';
        }
    }

    updatePlayerUI(track) {
        if (this.titleEl) {
            this.titleEl.textContent = track.title || 'Untitled Track';
            this.titleEl.setAttribute('title', track.title || 'Untitled Track');
        }
        if (this.artistEl) {
            this.artistEl.textContent = track.artist || 'Unknown Artist';
            this.artistEl.setAttribute('title', track.artist || 'Unknown Artist');
        }
        if (this.artworkEl) {
            this.artworkEl.src = track.coverUrl || '/static/images/default-cover.svg';
        }

        // Update OS Media Session metadata (for lock screen, Windows media overlay, keyboard controls)
        if ('mediaSession' in navigator && window.MediaMetadata) {
            const artwork = [];
            const coverSrc = track.coverUrl
                ? new URL(track.coverUrl, window.location.origin).href
                : new URL('/static/images/default-cover.svg', window.location.origin).href;
            artwork.push({ src: coverSrc, sizes: '512x512', type: 'image/png' });

            navigator.mediaSession.metadata = new MediaMetadata({
                title: track.title || 'Untitled Track',
                artist: track.artist || 'Unknown Artist',
                album: track.album || 'Huma Music',
                artwork: artwork
            });
        }
    }

    updateQueueUI() {
        const totalUserQueued = this.userQueue ? this.userQueue.length : 0;
        if (this.queueBadge) {
            this.queueBadge.textContent = totalUserQueued > 0 ? totalUserQueued : (this.queue ? this.queue.length : 0);
            if (totalUserQueued > 0) {
                this.queueBadge.style.background = 'linear-gradient(135deg, #7c3aed, #3b82f6)';
                this.queueBadge.style.color = '#ffffff';
                this.queueBadge.style.boxShadow = '0 0 10px rgba(124, 58, 237, 0.6)';
            } else {
                this.queueBadge.style.background = '';
                this.queueBadge.style.color = '';
                this.queueBadge.style.boxShadow = '';
            }
        }
        if (!this.queueItemsList) return;

        if (!this.currentTrack && totalUserQueued === 0 && (!this.queue || this.queue.length === 0)) {
            this.queueItemsList.innerHTML = '<div class="empty-queue-msg">Queue is currently empty.</div>';
            return;
        }

        this.queueItemsList.innerHTML = '';

        const escapeStr = (str) => {
            if (!str) return '';
            return String(str)
                .replace(/&/g, '&amp;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;');
        };

        // Section 1: Now Playing
        if (this.currentTrack) {
            const nowSec = document.createElement('div');
            nowSec.className = 'queue-section';
            nowSec.innerHTML = `
                <div class="queue-section-header">
                    <span>Now Playing</span>
                    ${this.isPlayingFromUserQueue ? '<span style="color:var(--blue-cyan); font-size:0.68rem; font-weight:700;">FROM QUEUE</span>' : ''}
                </div>
                <div class="queue-item playing">
                    <img src="${this.currentTrack.coverUrl || '/static/images/default-cover.svg'}" class="queue-item-thumb" alt="" onerror="this.src='/static/images/default-cover.svg'">
                    <div class="queue-item-info">
                        <span class="queue-item-title" title="${escapeStr(this.currentTrack.title || '')}">${escapeStr(this.currentTrack.title || 'Untitled')}</span>
                        <span class="queue-item-artist" title="${escapeStr(this.currentTrack.artist || '')}">${escapeStr(this.currentTrack.artist || 'Unknown Artist')}</span>
                    </div>
                </div>
            `;
            this.queueItemsList.appendChild(nowSec);
        }

        // Section 2: Next in Queue (Spotify User Priority Queue)
        if (totalUserQueued > 0) {
            const userSec = document.createElement('div');
            userSec.className = 'queue-section';
            
            const header = document.createElement('div');
            header.className = 'queue-section-header';
            header.innerHTML = `
                <span>Next in Queue (${totalUserQueued})</span>
                <button type="button" class="btn-queue-clear" id="btnClearUserQueue">Clear Queue</button>
            `;
            header.querySelector('#btnClearUserQueue').onclick = (e) => {
                e.stopPropagation();
                this.clearUserQueue();
            };
            userSec.appendChild(header);

            this.userQueue.forEach((item, idx) => {
                const el = document.createElement('div');
                el.className = 'queue-item';
                el.setAttribute('data-queue-idx', String(idx));
                el.innerHTML = `
                    <span class="queue-item-handle" title="Drag to reorder" style="cursor: grab; margin-right: 4px;">
                        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="3" y1="9" x2="21" y2="9"></line><line x1="3" y1="15" x2="21" y2="15"></line></svg>
                    </span>
                    <img src="${item.coverUrl || '/static/images/default-cover.svg'}" class="queue-item-thumb" alt="" onerror="this.src='/static/images/default-cover.svg'">
                    <div class="queue-item-info">
                        <span class="queue-item-title" title="${escapeStr(item.title || '')}">${escapeStr(item.title || 'Untitled')}</span>
                        <span class="queue-item-artist" title="${escapeStr(item.artist || '')}">${escapeStr(item.artist || 'Unknown Artist')}</span>
                    </div>
                    <button type="button" class="queue-item-remove" title="Remove from queue" aria-label="Remove from queue">&times;</button>
                `;

                el.querySelector('.queue-item-info').onclick = () => {
                    this.playFromUserQueue(idx);
                };

                el.querySelector('.queue-item-remove').onclick = (e) => {
                    e.stopPropagation();
                    this.removeFromUserQueue(idx);
                };

                userSec.appendChild(el);
            });

            this.setupQueueDragAndDrop(userSec, true);
            this.queueItemsList.appendChild(userSec);
        }

        // Section 3: Next From Playlist / Current Context
        if (this.queue && this.queue.length > 0) {
            const upcoming = [];
            const startIdx = (this.currentIndex >= 0) ? this.currentIndex + 1 : 0;
            for (let i = startIdx; i < this.queue.length; i++) {
                upcoming.push({ track: this.queue[i], idx: i });
            }
            if (upcoming.length < 5 && this.queue.length > 1) {
                for (let i = 0; i < Math.min(startIdx, 5 - upcoming.length); i++) {
                    upcoming.push({ track: this.queue[i], idx: i });
                }
            }

            if (upcoming.length > 0) {
                const playlistSec = document.createElement('div');
                playlistSec.className = 'queue-section';
                playlistSec.innerHTML = `
                    <div class="queue-section-header">
                        <span>Next From: Current Context</span>
                    </div>
                `;

                upcoming.slice(0, 15).forEach(({ track: item, idx }) => {
                    const el = document.createElement('div');
                    el.className = 'queue-item';
                    el.setAttribute('data-queue-idx', String(idx));
                    el.innerHTML = `
                        <span class="queue-item-handle" title="Drag to reorder" style="cursor: grab; margin-right: 4px;">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="3" y1="9" x2="21" y2="9"></line><line x1="3" y1="15" x2="21" y2="15"></line></svg>
                        </span>
                        <img src="${item.coverUrl || '/static/images/default-cover.svg'}" class="queue-item-thumb" alt="" onerror="this.src='/static/images/default-cover.svg'">
                        <div class="queue-item-info">
                            <span class="queue-item-title" title="${escapeStr(item.title || '')}">${escapeStr(item.title || 'Untitled')}</span>
                            <span class="queue-item-artist" title="${escapeStr(item.artist || '')}">${escapeStr(item.artist || 'Unknown Artist')}</span>
                        </div>
                        <button type="button" class="queue-item-remove" title="Remove from queue" aria-label="Remove from queue">&times;</button>
                    `;

                    el.querySelector('.queue-item-info').onclick = () => {
                        this.currentIndex = idx;
                        this.playTrack(this.queue[idx]);
                    };

                    el.querySelector('.queue-item-remove').onclick = (e) => {
                        e.stopPropagation();
                        this.removeFromQueue(idx);
                    };

                    playlistSec.appendChild(el);
                });

                this.setupQueueDragAndDrop(playlistSec, false);
                this.queueItemsList.appendChild(playlistSec);
            }
        }
    }

    setupQueueDragAndDrop(container, isUserQueue) {
        let draggedEl = null;

        const items = container.querySelectorAll('.queue-item[data-queue-idx]');
        items.forEach(item => {
            const handle = item.querySelector('.queue-item-handle');
            if (handle) {
                handle.addEventListener('mousedown', () => {
                    item.setAttribute('draggable', 'true');
                });
                handle.addEventListener('mouseup', () => {
                    item.setAttribute('draggable', 'false');
                });
                handle.addEventListener('mouseleave', () => {
                    if (!draggedEl) item.setAttribute('draggable', 'false');
                });
            }

            item.addEventListener('dragstart', (e) => {
                draggedEl = item;
                item.classList.add('dragging');
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', item.getAttribute('data-queue-idx') || '');
            });

            item.addEventListener('dragover', (e) => {
                e.preventDefault();
                if (!draggedEl || draggedEl === item) return;
                e.dataTransfer.dropEffect = 'move';

                const rect = item.getBoundingClientRect();
                const midpoint = rect.top + rect.height / 2;
                const isAfter = e.clientY > midpoint;

                if (isAfter) {
                    item.classList.remove('drag-over-top');
                    item.classList.add('drag-over-bottom');
                    if (item.nextElementSibling !== draggedEl) {
                        container.insertBefore(draggedEl, item.nextElementSibling);
                    }
                } else {
                    item.classList.remove('drag-over-bottom');
                    item.classList.add('drag-over-top');
                    if (item !== draggedEl.nextElementSibling) {
                        container.insertBefore(draggedEl, item);
                    }
                }
            });

            item.addEventListener('dragleave', () => {
                item.classList.remove('drag-over-top', 'drag-over-bottom');
            });

            item.addEventListener('dragend', () => {
                if (!draggedEl) return;
                draggedEl.classList.remove('dragging');
                draggedEl.setAttribute('draggable', 'false');
                container.querySelectorAll('.queue-item').forEach(i => i.classList.remove('drag-over-top', 'drag-over-bottom'));

                // Reconstruct array order from DOM
                const allItems = Array.from(container.querySelectorAll('.queue-item[data-queue-idx]'));
                const newIndices = allItems.map(i => parseInt(i.getAttribute('data-queue-idx'), 10)).filter(n => !isNaN(n));

                if (newIndices.length > 0) {
                    if (isUserQueue) {
                        const reordered = newIndices.map(i => this.userQueue[i]);
                        this.userQueue = reordered;
                    } else {
                        // For context queue
                        const oldTracks = newIndices.map(i => this.queue[i]);
                        const sortedIndices = [...newIndices].sort((a, b) => a - b);
                        sortedIndices.forEach((pos, idx) => {
                            this.queue[pos] = oldTracks[idx];
                        });
                        if (this.currentTrack) {
                            this.currentIndex = this.queue.findIndex(t => t.id === this.currentTrack.id);
                        }
                    }

                    this.saveState();
                    this.updateQueueUI();
                }

                draggedEl = null;
            });
        });
    }
    }

    removeFromQueue(index) {
        if (index < 0 || index >= this.queue.length) return;
        const removedTrack = this.queue[index];
        this.queue.splice(index, 1);
        if (this.originalQueue && this.originalQueue.length > 0) {
            const origIdx = this.originalQueue.findIndex(t => t.id === removedTrack.id);
            if (origIdx !== -1) {
                this.originalQueue.splice(origIdx, 1);
            }
        }
        if (index === this.currentIndex) {
            if (this.queue.length > 0) {
                this.currentIndex = index % this.queue.length;
                this.playTrack(this.queue[this.currentIndex]);
            } else {
                this.audio.pause();
                this.currentTrack = null;
                this.currentIndex = -1;
                this.setPlayState(false);
            }
        } else if (index < this.currentIndex) {
            this.currentIndex--;
        }
        this.updateQueueUI();
        this.saveState();
    }

    formatTime(sec) {
        if (isNaN(sec) || sec < 0) return '0:00';
        const mins = Math.floor(sec / 60);
        const secs = Math.floor(sec % 60);
        return `${mins}:${secs < 10 ? '0' : ''}${secs}`;
    }

    saveState() {
        try {
            const state = {
                currentTrack: this.currentTrack,
                queue: this.queue,
                originalQueue: this.originalQueue,
                userQueue: this.userQueue,
                currentIndex: this.currentIndex,
                isShuffle: this.isShuffle,
                isRepeat: this.isRepeat,
                volume: this.audio ? this.audio.volume : 0.8
            };
            sessionStorage.setItem('hybrid_player_state', JSON.stringify(state));
        } catch (e) {
            // Ignore quota errors
        }
    }

    restoreState() {
        try {
            const raw = sessionStorage.getItem('hybrid_player_state');
            if (!raw) return;
            const state = JSON.parse(raw);
            if (state && state.currentTrack) {
                this.queue = state.queue || [];
                this.originalQueue = state.originalQueue || [...this.queue];
                this.userQueue = state.userQueue || [];
                this.currentIndex = state.currentIndex || 0;
                this.currentTrack = state.currentTrack;
                this.isShuffle = !!state.isShuffle;
                this.isRepeat = !!state.isRepeat;
                if (this.btnShuffle) this.btnShuffle.classList.toggle('active', this.isShuffle);
                if (this.btnRepeat) this.btnRepeat.classList.toggle('active', this.isRepeat);
                this.updatePlayerUI(this.currentTrack);
                this.updateQueueUI();
                this.loadLyricsForTrack(this.currentTrack);
                if (state.volume !== undefined) {
                    this.setVolume(state.volume);
                }
            }
        } catch (e) {
            sessionStorage.removeItem('hybrid_player_state');
        }
    }

    /* ==========================================================
       Synced Lyrics & Captions Engine
       ========================================================== */

    loadClientLyricsCache() {
        try {
            const raw = localStorage.getItem('hybrid_lyrics_cache_v1') || localStorage.getItem('golfy_lyrics_cache_v1');
            if (!raw) return {};
            const parsed = JSON.parse(raw);
            return (parsed && typeof parsed === 'object') ? parsed : {};
        } catch (e) {
            return {};
        }
    }

    saveClientLyricsCache() {
        try {
            const keys = Object.keys(this.clientLyricsCache || {});
            if (keys.length > 80) {
                // Prune oldest keys to keep localStorage lightweight
                const toRemove = keys.slice(0, keys.length - 80);
                toRemove.forEach(k => delete this.clientLyricsCache[k]);
            }
            localStorage.setItem('hybrid_lyrics_cache_v1', JSON.stringify(this.clientLyricsCache));
        } catch (e) {
            // Ignore storage quota errors
        }
    }

    cacheTrackLyrics(key, lyrics) {
        if (!key || !Array.isArray(lyrics) || lyrics.length === 0) return;
        const normKey = String(key);
        this.clientLyricsCache[normKey] = lyrics;
        this.saveClientLyricsCache();

        // If this track is currently loaded and waiting for lyrics, render immediately
        if (this.currentTrack) {
            const curId = String(this.currentTrack.id || '');
            const curVid = this.currentTrack.youtubeVideoId || curId.replace(/^yt_/, '');
            if (normKey === curId || normKey === `song_${curId}` || normKey === `yt_${curVid}`) {
                if (!this.currentLyrics || this.currentLyrics.length === 0) {
                    this.currentLyrics = lyrics;
                    if (this.lyricsAvailDot) {
                        this.lyricsAvailDot.style.display = 'inline-block';
                    }
                    this.renderLyricsLines();
                    this.syncLyricsToTime(this.audio ? (this.audio.currentTime || 0) : 0, true);
                }
            }
        }
    }

    getCachedTrackLyrics(track) {
        if (!track) return null;
        if (Array.isArray(track.lyrics) && track.lyrics.length > 0) {
            return track.lyrics;
        }
        if (typeof track.lyrics === 'string' && track.lyrics.trim().startsWith('[')) {
            try {
                const parsed = JSON.parse(track.lyrics);
                if (Array.isArray(parsed) && parsed.length > 0) {
                    track.lyrics = parsed;
                    return parsed;
                }
            } catch (e) {}
        }

        const idStr = String(track.id || '');
        const vid = track.youtubeVideoId || idStr.replace(/^yt_/, '');
        const candidateKeys = [
            idStr,
            `song_${idStr}`,
            vid ? `yt_${vid}` : ''
        ].filter(Boolean);

        for (const k of candidateKeys) {
            const hit = this.clientLyricsCache[k];
            if (Array.isArray(hit) && hit.length > 0) {
                return hit;
            }
        }
        return null;
    }

    toggleLyricsPanel() {
        if (!this.lyricsPanel) return;
        const isOpen = this.lyricsPanel.classList.contains('open');
        if (isOpen) {
            this.closeLyricsPanel();
        } else {
            this.openLyricsPanel();
        }
    }

    openLyricsPanel() {
        if (!this.lyricsPanel) return;
        this.lyricsPanel.classList.add('open', 'show', 'active');
        this.lyricsPanel.style.display = 'flex';
        this.lyricsPanel.setAttribute('aria-hidden', 'false');
        if (this.btnLyricsToggle) {
            this.btnLyricsToggle.classList.add('active');
        }
        // Center the currently active line when opening the panel
        setTimeout(() => {
            this.syncLyricsToTime(this.audio ? (this.audio.currentTime || 0) : 0, true);
        }, 120);
    }

    closeLyricsPanel() {
        if (!this.lyricsPanel) return;
        this.lyricsPanel.classList.remove('open', 'show', 'active');
        this.lyricsPanel.style.display = 'none';
        this.lyricsPanel.setAttribute('aria-hidden', 'true');
        if (this.btnLyricsToggle) {
            this.btnLyricsToggle.classList.remove('active');
        }
    }

    escapeLyricsHtml(str) {
        if (!str) return '';
        return String(str).replace(/[&<>'"]/g, tag => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            "'": '&#39;',
            '"': '&quot;'
        }[tag] || tag));
    }

    async loadLyricsForTrack(track) {
        if (!track) return;

        // Update lyrics header metadata
        if (this.lyricsSongTitle) this.lyricsSongTitle.textContent = track.title || 'Untitled Track';
        if (this.lyricsSongArtist) this.lyricsSongArtist.textContent = track.artist || 'Unknown Artist';
        if (this.lyricsArtwork) {
            this.lyricsArtwork.src = track.coverUrl || '/static/images/default-cover.svg';
        }

        const trackKey = String(track.id || track.songId || track.title || '');
        this.lyricsLoadingTrackKey = trackKey;
        this.currentLyrics = [];
        this.activeLyricIndex = -1;

        // Fast path: if lyrics were pre-downloaded (saved song row or prefetched top search result),
        // render immediately in 0ms without making a realtime network pull!
        const preloadedLyrics = this.getCachedTrackLyrics(track);
        if (preloadedLyrics && preloadedLyrics.length > 0) {
            this.currentLyrics = preloadedLyrics;
            if (this.lyricsAvailDot) {
                this.lyricsAvailDot.style.display = 'inline-block';
            }
            this.renderLyricsLines();
            this.syncLyricsToTime(this.audio ? (this.audio.currentTime || 0) : 0, true);
            return;
        }

        if (this.lyricsAvailDot) {
            this.lyricsAvailDot.style.display = 'none';
        }

        if (this.lyricsLinesContainer) {
            this.lyricsLinesContainer.innerHTML = `
                <div class="lyrics-placeholder">
                    <div class="lyrics-loading-spinner"></div>
                    <p>Loading synced captions &amp; lyrics...</p>
                </div>
            `;
        }

        let endpoint = null;
        const isLive = track.isLiveStream || (typeof track.id === 'string' && track.id.startsWith('yt_'));

        if (isLive) {
            const vid = track.youtubeVideoId || String(track.id).replace(/^yt_/, '');
            if (vid) {
                const params = new URLSearchParams({
                    title: track.title || '',
                    artist: track.artist || '',
                    duration: track.duration || 0
                });
                endpoint = `/api/youtube/lyrics/${encodeURIComponent(vid)}?${params.toString()}`;
            }
        } else if (track.id) {
            endpoint = `/api/lyrics/${encodeURIComponent(track.id)}`;
        }

        if (!endpoint) {
            if (this.lyricsLinesContainer) {
                this.lyricsLinesContainer.innerHTML = `
                    <div class="lyrics-placeholder">
                        <p>No synced captions available for this track.</p>
                    </div>
                `;
            }
            return;
        }

        try {
            const resp = await fetch(endpoint, { credentials: 'same-origin' });
            const data = await resp.json();

            // Ignore stale response if user switched tracks while fetching
            if (this.lyricsLoadingTrackKey !== trackKey) return;

            if (resp.ok && data && data.success && Array.isArray(data.lyrics) && data.lyrics.length > 0) {
                this.currentLyrics = data.lyrics;
                track.lyrics = data.lyrics;
                // Cache permanently on client so subsequent plays never re-fetch
                if (isLive) {
                    const vid = track.youtubeVideoId || String(track.id).replace(/^yt_/, '');
                    this.cacheTrackLyrics(`yt_${vid}`, data.lyrics);
                } else if (track.id) {
                    this.cacheTrackLyrics(`song_${track.id}`, data.lyrics);
                }
                if (this.lyricsAvailDot) {
                    this.lyricsAvailDot.style.display = 'inline-block';
                }
                this.renderLyricsLines();
                this.syncLyricsToTime(this.audio ? (this.audio.currentTime || 0) : 0, true);
            } else {
                if (this.lyricsLinesContainer) {
                    this.lyricsLinesContainer.innerHTML = `
                        <div class="lyrics-placeholder">
                            <p>No synced captions found for "${this.escapeLyricsHtml(track.title || 'this song')}".</p>
                        </div>
                    `;
                }
            }
        } catch (err) {
            if (this.lyricsLoadingTrackKey !== trackKey) return;
            console.warn('Failed to load synced lyrics:', err);
            if (this.lyricsLinesContainer) {
                this.lyricsLinesContainer.innerHTML = `
                    <div class="lyrics-placeholder">
                        <p>Unable to load captions right now.</p>
                    </div>
                `;
            }
        }
    }

    renderLyricsLines() {
        if (!this.lyricsLinesContainer) return;
        if (!this.currentLyrics || this.currentLyrics.length === 0) {
            this.lyricsLinesContainer.innerHTML = `
                <div class="lyrics-placeholder">
                    <p>No synced captions available for this song.</p>
                </div>
            `;
            return;
        }

        this.lyricsLinesContainer.innerHTML = this.currentLyrics.map((item, idx) => {
            const timeSec = parseFloat(item.time) || 0;
            return `
                <div class="lyrics-line lyric-line" data-index="${idx}" data-time="${timeSec}">${this.escapeLyricsHtml(item.text)}</div>
            `;
        }).join('');

        // Allow clicking any lyric line to seek the song directly to that timestamp
        const lineEls = this.lyricsLinesContainer.querySelectorAll('.lyrics-line, .lyric-line');
        lineEls.forEach(el => {
            el.addEventListener('click', () => {
                const seekTime = parseFloat(el.getAttribute('data-time'));
                if (!isNaN(seekTime) && this.audio) {
                    this.audio.currentTime = seekTime;
                    if (this.audio.paused) {
                        this.audio.play().catch(console.error);
                    }
                    this.syncLyricsToTime(seekTime, true);
                }
            });
        });
    }

    syncLyricsToTime(currentTime, forceScroll = false) {
        if (!this.currentLyrics || this.currentLyrics.length === 0 || !this.lyricsLinesContainer) {
            return;
        }

        // Slight 0.15s lookahead for crisp vocal highlight synchronization
        const effectiveTime = currentTime + 0.15;
        let newActiveIdx = -1;

        for (let i = 0; i < this.currentLyrics.length; i++) {
            if (this.currentLyrics[i].time <= effectiveTime) {
                newActiveIdx = i;
            } else {
                break;
            }
        }

        if (newActiveIdx === this.activeLyricIndex && !forceScroll) {
            return;
        }

        this.activeLyricIndex = newActiveIdx;
        const lineEls = this.lyricsLinesContainer.querySelectorAll('.lyrics-line, .lyric-line');
        let activeEl = null;

        lineEls.forEach((el, idx) => {
            el.classList.remove('active', 'past');
            if (idx < newActiveIdx) {
                el.classList.add('past');
            } else if (idx === newActiveIdx) {
                el.classList.add('active');
                activeEl = el;
            }
        });

        // Smoothly center the highlighted line inside the lyrics scroll container while keeping surrounding lines visible
        if (activeEl && this.lyricsScrollStage && this.lyricsPanel && this.lyricsPanel.classList.contains('open')) {
            const stageRect = this.lyricsScrollStage.getBoundingClientRect();
            const elRect = activeEl.getBoundingClientRect();
            const offset = (elRect.top - stageRect.top) - (stageRect.height / 2) + (elRect.height / 2);

            this.lyricsScrollStage.scrollBy({
                top: offset,
                behavior: forceScroll ? 'auto' : 'smooth'
            });
        }
    }
}

// Global player singleton
window.playerInstance = null;
window.hybridPlayer = null;

function initGlobalPlayer() {
    if (!window.playerInstance) {
        const audio = document.getElementById('globalAudioPlayer');
        if (audio) {
            window.playerInstance = window.hybridPlayer = new HybridPlayer();
        }
    } else if (!window.hybridPlayer) {
        window.hybridPlayer = window.playerInstance;
    }
    return window.playerInstance;
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initGlobalPlayer);
} else {
    initGlobalPlayer();
}

window.initGlobalPlayer = initGlobalPlayer;

function parseRowLyrics(row, player) {
    if (!row) return null;
    const rawLyrics = row.getAttribute('data-song-lyrics');
    if (!rawLyrics || !rawLyrics.trim().startsWith('[')) return null;
    try {
        const parsed = JSON.parse(rawLyrics);
        if (Array.isArray(parsed) && parsed.length > 0) {
            const songId = parseInt(row.getAttribute('data-song-id'));
            if (player && songId) {
                player.cacheTrackLyrics(`song_${songId}`, parsed);
            }
            return parsed;
        }
    } catch (e) {}
    return null;
}

// Row play helper
function playSongFromElement(target) {
    const player = window.playerInstance || window.hybridPlayer || initGlobalPlayer();
    if (!player || !target) return;
    if (typeof player.unlockAudio === 'function') {
        player.unlockAudio();
    }
    const row = target.nodeType ? (target.classList.contains('track-row') ? target : target.closest('.track-row')) : target;
    const el = row || (target.getAttribute && target.getAttribute('data-song-id') ? target : null);
    if (!el) return;

    const rawId = el.getAttribute('data-song-id');
    const cleanId = String(rawId || '').replace(/^song_/, '');
    const numId = parseInt(cleanId, 10);
    const audioUrl = el.getAttribute('data-audio-url') || (numId ? `/music/stream/${numId}` : null);
    if (!audioUrl) return;

    const track = {
        id: numId || rawId,
        songId: numId || rawId,
        title: el.getAttribute('data-song-title') || el.querySelector('.track-cell-title')?.textContent?.trim() || 'Track',
        artist: el.getAttribute('data-song-artist') || el.querySelector('.track-cell-artist')?.textContent?.trim() || 'Artist',
        audioUrl: audioUrl,
        coverUrl: el.getAttribute('data-cover-url') || (numId ? `/music/cover/${numId}` : null),
        lyrics: parseRowLyrics(el, player)
    };

    // Gather unique tracks from page for queue
    const allRows = document.querySelectorAll('.track-row[data-audio-url], .track-row[data-song-id]');
    const seenIds = new Set();
    const queue = [];
    allRows.forEach(r => {
        const rRawId = r.getAttribute('data-song-id');
        if (!rRawId || seenIds.has(rRawId)) return;
        seenIds.add(rRawId);
        const rCleanId = String(rRawId).replace(/^song_/, '');
        const rNumId = parseInt(rCleanId, 10);
        queue.push({
            id: rNumId || rRawId,
            songId: rNumId || rRawId,
            title: r.getAttribute('data-song-title') || r.querySelector('.track-cell-title')?.textContent?.trim() || 'Track',
            artist: r.getAttribute('data-song-artist') || r.querySelector('.track-cell-artist')?.textContent?.trim() || 'Artist',
            audioUrl: r.getAttribute('data-audio-url') || (rNumId ? `/music/stream/${rNumId}` : null),
            coverUrl: r.getAttribute('data-cover-url') || (rNumId ? `/music/cover/${rNumId}` : null),
            lyrics: parseRowLyrics(r, player)
        });
    });

    player.playTrack(track, queue.length > 0 ? queue : [track]);
}

// Add track to queue from row
function queueTrackFromRow(target) {
    const player = window.playerInstance || window.hybridPlayer || initGlobalPlayer();
    if (!player || !target) return;
    const row = target.nodeType ? (target.classList.contains('track-row') ? target : target.closest('.track-row')) : target;
    const el = row || (target.getAttribute && target.getAttribute('data-song-id') ? target : null);
    if (!el) return;

    const rawId = el.getAttribute('data-song-id');
    const cleanId = String(rawId || '').replace(/^song_/, '');
    const numId = parseInt(cleanId, 10);
    const audioUrl = el.getAttribute('data-audio-url') || (numId ? `/music/stream/${numId}` : null);

    const track = {
        id: numId || rawId,
        songId: numId || rawId,
        title: el.getAttribute('data-song-title') || el.querySelector('.track-cell-title')?.textContent?.trim() || 'Track',
        artist: el.getAttribute('data-song-artist') || el.querySelector('.track-cell-artist')?.textContent?.trim() || 'Artist',
        audioUrl: audioUrl,
        coverUrl: el.getAttribute('data-cover-url') || (numId ? `/music/cover/${numId}` : null),
        lyrics: parseRowLyrics(el, player)
    };
    player.addToQueue(track);
    showToast(`Added "${track.title}" to play queue.`, 'info');
}

// Play all songs helper
function playAllSongs() {
    const rows = document.querySelectorAll('.track-row[data-audio-url], .track-row[data-song-id]');
    if (rows.length > 0) {
        playSongFromElement(rows[0]);
    } else {
        showToast('No songs to play.', 'warning');
    }
}

// Play track by ID helper
function playSongById(songId) {
    if (!songId) return;
    const player = window.playerInstance || window.hybridPlayer || initGlobalPlayer();
    if (!player) return;
    if (typeof player.unlockAudio === 'function') {
        player.unlockAudio();
    }

    const cleanId = String(songId).replace(/^song_/, '');
    // Specifically search for a track-row or element with data-audio-url, NOT just any element with data-song-id (which could be the heart button!)
    const el = document.querySelector(`.track-row[data-song-id="${songId}"], .track-row[data-song-id="${cleanId}"], [data-song-id="${cleanId}"][data-audio-url]`);
    if (el) {
        playSongFromElement(el);
    } else {
        const numId = parseInt(cleanId, 10);
        player.playTrack({
            id: numId || songId,
            songId: numId || songId,
            title: 'Track',
            artist: 'Huma',
            audioUrl: `/music/stream/${cleanId}`,
            coverUrl: `/music/cover/${cleanId}`
        });
    }
}

// Global exposure
window.playSongFromElement = playSongFromElement;
window.queueTrackFromRow = queueTrackFromRow;
window.playAllSongs = playAllSongs;
window.playSongById = playSongById;
