/**
 * Hybrid Music Listener - Main JavaScript Utilities
 * Handles CSRF-protected AJAX requests, toast notifications, modals, and responsive layout.
 */

// Retrieve active CSRF token from document meta tag
function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
}

// Wrapper around fetch to automatically attach CSRF token and standard headers
async function fetchWithCsrf(url, options = {}) {
    const opts = { ...options };
    opts.credentials = opts.credentials || 'same-origin';
    opts.headers = {
        'X-CSRF-Token': getCsrfToken(),
        'X-Requested-With': 'XMLHttpRequest',
        ...(opts.headers || {})
    };

    if (opts.body && typeof opts.body === 'object' && !(opts.body instanceof FormData)) {
        opts.headers['Content-Type'] = 'application/json';
        opts.body = JSON.stringify(opts.body);
    }

    try {
        const response = await fetch(url, opts);
        const data = await response.json().catch(() => ({}));
        return { ok: response.ok, status: response.status, data };
    } catch (err) {
        console.error('Fetch request error:', err);
        return { ok: false, status: 0, data: { error: 'Network error or server unreachable.' } };
    }
}

// Dynamic Toast Notification System
function showToast(message, type = 'info', duration = 4000) {
    const container = document.getElementById('toastContainer');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast toast-${type} animate-slide-in`;
    
    const textSpan = document.createElement('span');
    textSpan.className = 'toast-message';
    textSpan.textContent = message;
    
    const closeBtn = document.createElement('button');
    closeBtn.className = 'toast-close';
    closeBtn.innerHTML = '&times;';
    closeBtn.onclick = () => toast.remove();

    toast.appendChild(textSpan);
    toast.appendChild(closeBtn);
    container.appendChild(toast);

    if (duration > 0) {
        setTimeout(() => {
            if (toast.parentElement) {
                toast.style.opacity = '0';
                toast.style.transform = 'translateX(50px)';
                toast.style.transition = 'all 0.3s ease';
                setTimeout(() => toast.remove(), 300);
            }
        }, duration);
    }
}

// Global Track Action Dropdown Toggle (Floating Glass Triple-Dot Menu)
function toggleTrackDropdown(event, button) {
    if (event) {
        event.stopPropagation();
        event.preventDefault();
    }
    // Close other open dropdowns
    document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
        if (m !== button.nextElementSibling) {
            m.classList.remove('show');
            m.style.display = 'none';
        }
    });

    const menu = button.nextElementSibling;
    if (menu) {
        const isShown = menu.classList.contains('show');
        if (isShown) {
            menu.classList.remove('show');
            menu.style.display = 'none';
        } else {
            menu.classList.add('show');
            menu.style.display = 'flex';
        }
    }
}

// Action dropdown menu handler (backward compatible)
function toggleDropdown(button) {
    toggleTrackDropdown(window.event, button);
}

// Close dropdowns when clicking outside
document.addEventListener('click', (e) => {
    if (!e.target.closest('.action-dropdown-wrapper') && !e.target.closest('.track-menu-wrapper')) {
        document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
            m.classList.remove('show');
            m.style.display = 'none';
        });
    }
});

// Close floating dropdowns & modals on Escape key
document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
            m.classList.remove('show');
            m.style.display = 'none';
        });
        document.querySelectorAll('.modal-backdrop.show').forEach(m => m.classList.remove('show'));
    }
});

// Mobile Sidebar Toggle
document.addEventListener('DOMContentLoaded', () => {
    const menuToggle = document.getElementById('menuToggleBtn');
    const sidebar = document.getElementById('appSidebar');

    if (menuToggle && sidebar) {
        menuToggle.addEventListener('click', (e) => {
            e.stopPropagation();
            sidebar.classList.toggle('open');
        });

        document.addEventListener('click', (e) => {
            if (sidebar.classList.contains('open') && !sidebar.contains(e.target)) {
                sidebar.classList.remove('open');
            }
        });
    }

    // Auto-dismiss server-rendered flash toasts
    document.querySelectorAll('.toast').forEach(toast => {
        setTimeout(() => {
            if (toast.parentElement) toast.remove();
        }, 5000);
    });
});

// Confirm and execute song deletion
async function confirmDeleteSong(target, songTitle) {
    let songId = null;
    let title = songTitle || '';
    if (target && typeof target === 'object' && target.nodeType) {
        const row = target.classList.contains('track-row') ? target : target.closest('.track-row');
        if (row) {
            songId = row.getAttribute('data-song-id');
            title = row.getAttribute('data-song-title') || row.querySelector('.track-cell-title')?.textContent?.trim() || title;
        }
    } else if (typeof target === 'number' || typeof target === 'string') {
        songId = target;
    }

    if (!songId) {
        console.warn('confirmDeleteSong: No songId resolved from target');
        return;
    }

    if (!confirm(`Are you sure you want to delete "${title || 'this track'}"? This will permanently remove the audio file.`)) {
        return;
    }

    const res = await fetchWithCsrf(`/api/songs/${songId}`, { method: 'DELETE' });
    if (res.ok && res.data.success) {
        showToast(res.data.message || 'Song deleted successfully.', 'success');
        const row = document.querySelector(`tr[data-song-id="${songId}"]`);
        if (row) {
            row.style.opacity = '0';
            row.style.transform = 'scale(0.95)';
            row.style.transition = 'all 0.25s ease';
            setTimeout(() => row.remove(), 250);
        }
    } else {
        showToast(res.data.error || 'Failed to delete song.', 'error');
    }
}

// ==========================================
// Seamless Single-Page App Navigation
// Keeps audio playing uninterrupted across navbar & page switches
// ==========================================

let isNavigating = false;

async function navigateTo(url, pushState = true) {
    if (isNavigating) return;
    let targetUrl;
    try {
        targetUrl = new URL(url, window.location.origin);
    } catch (e) {
        return;
    }

    // Bypass SPA navigation for logout or non-app targets
    if (targetUrl.pathname.includes('/logout')) {
        window.location.href = targetUrl.href;
        return;
    }

    const currentContent = document.querySelector('.spatial-stage-content') || document.querySelector('.content-wrapper') || document.getElementById('mainContent');
    if (!currentContent) {
        return;
    }

    isNavigating = true;
    currentContent.style.opacity = '0.4';
    currentContent.style.transform = 'translateY(4px)';
    currentContent.style.transition = 'opacity 0.15s ease, transform 0.15s ease';

    try {
        const response = await fetch(targetUrl.href, {
            headers: {
                'X-Requested-With': 'XMLHttpRequest'
            }
        });

        // Handle redirection (e.g., session expired -> redirect to login)
        if (response.redirected) {
            window.location.href = response.url;
            return;
        }

        if (!response.ok) {
            console.warn(`SPA navigation HTTP ${response.status} on ${targetUrl.pathname}`);
            showToast('Unable to load page content.', 'warning');
            return;
        }

        const html = await response.text();
        const doc = new DOMParser().parseFromString(html, 'text/html');

        // Update page title
        if (doc.title) {
            document.title = doc.title;
        }

        // Update CSRF token if refreshed in meta tag
        const newMeta = doc.querySelector('meta[name="csrf-token"]');
        const currentMeta = document.querySelector('meta[name="csrf-token"]');
        if (newMeta && currentMeta) {
            currentMeta.setAttribute('content', newMeta.getAttribute('content'));
        }

        // Swap out page content
        const newContent = doc.querySelector('.spatial-stage-content') || doc.querySelector('.content-wrapper') || doc.getElementById('mainContent');
        if (newContent) {
            currentContent.innerHTML = newContent.innerHTML;

            // Re-execute any dynamic scripts contained in the injected view
            const scripts = currentContent.querySelectorAll('script');
            scripts.forEach(oldScript => {
                const newScript = document.createElement('script');
                Array.from(oldScript.attributes).forEach(attr => newScript.setAttribute(attr.name, attr.value));
                newScript.textContent = oldScript.textContent;
                oldScript.parentNode.replaceChild(newScript, oldScript);
            });
        }

        // Inject new flashed toasts from server
        const newToasts = doc.querySelectorAll('#toastContainer .toast');
        const toastContainer = document.getElementById('toastContainer');
        if (toastContainer && newToasts.length > 0) {
            newToasts.forEach(toast => {
                toastContainer.appendChild(toast.cloneNode(true));
                setTimeout(() => {
                    if (toast.parentElement) toast.remove();
                }, 4000);
            });
        }

        // Update active class on sidebar & mobile navigation links
        const targetPath = targetUrl.pathname;
        document.querySelectorAll('.spatial-nav-link, .sidebar-nav-list a, .mobile-nav-tab, .sidebar-nav .nav-item').forEach(link => {
            try {
                const linkPath = new URL(link.href, window.location.origin).pathname;
                const isExact = (linkPath === targetPath);
                const isPrefix = (linkPath !== '/' && targetPath.startsWith(linkPath));
                if (isExact || isPrefix) {
                    link.classList.add('active');
                } else {
                    link.classList.remove('active');
                }
            } catch (e) {}
        });

        // Close mobile sidebar if open
        const sidebar = document.getElementById('appSidebar');
        if (sidebar && sidebar.classList.contains('open')) {
            sidebar.classList.remove('open');
        }

        // Push new URL into browser history
        if (pushState) {
            window.history.pushState({ url: targetUrl.href }, '', targetUrl.href);
        }

        // Scroll back to top smoothly
        window.scrollTo({ top: 0, behavior: 'instant' });

        // Initialize page-specific behaviors inside isolated try/catches
        try { if (typeof initAudioUpload === 'function') initAudioUpload(); } catch (e) { console.warn(e); }
        try { if (typeof initYoutubeSearch === 'function') initYoutubeSearch(); } catch (e) { console.warn(e); }
        try { if (typeof initPlaylistSortable === 'function') initPlaylistSortable(); } catch (e) { console.warn(e); }

        if (window.logger) {
            window.logger.info({ url: targetUrl.href }, 'Seamless SPA page navigation completed');
        }

        document.dispatchEvent(new CustomEvent('page:navigated', { detail: { url: targetUrl.href } }));

    } catch (err) {
        console.error('Seamless navigation error (keeping audio alive):', err);
        showToast('Navigation issue encountered. Keeping audio playing.', 'warning');
        // CRITICAL: DO NOT reload window.location.href, so audio NEVER stops!
    } finally {
        currentContent.style.opacity = '1';
        currentContent.style.transform = 'translateY(0)';
        isNavigating = false;
    }
}

// Make navigateTo globally accessible
window.navigateTo = navigateTo;

// Intercept clicks on links for seamless navigation
document.addEventListener('click', (e) => {
    const link = e.target.closest('a');
    if (!link) return;

    const href = link.getAttribute('href');
    if (!href) return;

    // Ignore anchors, javascript: URLs, downloads, and new tabs
    if (href.startsWith('#') || href.startsWith('javascript:')) return;
    if (link.getAttribute('target') === '_blank') return;
    if (link.hasAttribute('download')) return;

    // Check same origin
    let targetUrl;
    try {
        targetUrl = new URL(link.href, window.location.origin);
    } catch {
        return;
    }

    if (targetUrl.origin !== window.location.origin) return;

    // Do not intercept streaming, audio, covers, or logout
    if (targetUrl.pathname.startsWith('/api/') || targetUrl.pathname.includes('/logout')) {
        return;
    }

    // Do not intercept admin login if coming from non-admin
    if (targetUrl.pathname === '/admin/login' && !window.location.pathname.startsWith('/admin')) {
        return;
    }

    e.preventDefault();
    navigateTo(targetUrl.href);
});

// Handle browser Back / Forward buttons without stopping audio
window.addEventListener('popstate', () => {
    navigateTo(window.location.href, false);
});

// Intercept GET filter/search forms inside content wrapper
document.addEventListener('submit', (e) => {
    const form = e.target;
    // Bypass client-side forms such as YouTube search and AJAX forms
    if (form.id === 'ytSearchForm' || form.hasAttribute('data-no-spa') || form.getAttribute('data-ajax') === 'true') {
        return;
    }

    if (form.method && form.method.toUpperCase() === 'GET' && form.closest('.content-wrapper')) {
        e.preventDefault();
        const url = new URL(form.action || window.location.href, window.location.origin);
        const formData = new FormData(form);
        for (const [key, value] of formData.entries()) {
            if (value) {
                url.searchParams.set(key, value);
            } else {
                url.searchParams.delete(key);
            }
        }
        navigateTo(url.href);
    }
});

// Check for active broadcast notifications
async function checkSystemNotifications() {
    try {
        const res = await fetchWithCsrf('/api/notifications/active');
        if (res.ok && res.data && res.data.success && Array.isArray(res.data.notifications)) {
            const seenKey = 'hybrid_seen_notifications';
            let seen = [];
            try { seen = JSON.parse(localStorage.getItem(seenKey) || '[]'); } catch(e){}
            res.data.notifications.forEach(n => {
                if (!seen.includes(n.id)) {
                    seen.push(n.id);
                    showToast(`📢 ${n.title}: ${n.message}`, n.level === 'urgent' ? 'error' : (n.level || 'info'), 7000);
                }
            });
            try { localStorage.setItem(seenKey, JSON.stringify(seen.slice(-50))); } catch(e){}
        }
    } catch (e) {}
}

document.addEventListener('DOMContentLoaded', () => {
    checkSystemNotifications();
    initNetworkMonitor();
});

// ==========================================
// Network Connectivity & Health Monitoring
// Shows No Internet, Slow Internet, and Server Error states
// ==========================================
function isLocalOrSameSite() {
    const host = window.location.hostname.toLowerCase();
    return (
        host === 'localhost' ||
        host === '127.0.0.1' ||
        host === '127.0.0.2' ||
        host === 'huma.com' ||
        host.endsWith('.local') ||
        host.startsWith('192.168.') ||
        host.startsWith('10.') ||
        host.startsWith('172.') ||
        window.location.origin === document.location.origin
    );
}

function initNetworkMonitor() {
    const banner = document.getElementById('networkStatusBanner');
    const icon = document.getElementById('networkStatusIcon');
    const text = document.getElementById('networkStatusText');
    if (!banner || !icon || !text) return;

    let isOffline = !navigator.onLine;
    let isServerError = false;
    let isSlow = false;

    function renderBanner() {
        // If on same-site / localhost, do NOT show server connection error banner
        if (isLocalOrSameSite()) {
            isServerError = false;
        }

        if (isOffline && !isLocalOrSameSite()) {
            banner.className = 'network-status-banner banner-offline';
            icon.textContent = '📡';
            text.textContent = 'No Internet Connection. Offline mode active.';
            banner.style.display = 'flex';
        } else if (isServerError && !isLocalOrSameSite()) {
            banner.className = 'network-status-banner banner-server-error';
            icon.textContent = '⚠️';
            text.textContent = 'Error connecting to server. Server may be offline.';
            banner.style.display = 'flex';
        } else if (isSlow && !isLocalOrSameSite()) {
            banner.className = 'network-status-banner banner-slow';
            icon.textContent = '🐢';
            text.textContent = 'Slow Internet Connection detected. Audio may buffer.';
            banner.style.display = 'flex';
        } else {
            banner.style.display = 'none';
        }
    }

    async function checkServerHealth() {
        if (isLocalOrSameSite()) {
            isServerError = false;
            renderBanner();
            return;
        }

        if (!navigator.onLine) {
            isOffline = true;
            isServerError = false;
            isSlow = false;
            renderBanner();
            return;
        }

        isOffline = false;
        const start = performance.now();
        try {
            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 6000);
            const res = await fetch('/api/notifications/active', {
                method: 'GET',
                signal: controller.signal,
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            });
            clearTimeout(timeoutId);
            const latency = performance.now() - start;

            if (res.ok) {
                isServerError = false;
                const conn = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
                const isConnSlow = conn && (conn.effectiveType === '2g' || conn.effectiveType === 'slow-2g' || (conn.downlink && conn.downlink < 0.8));
                isSlow = isConnSlow || latency > 2500;
            } else if (res.status >= 500 || res.status === 0) {
                isServerError = true;
                isSlow = false;
            } else {
                isServerError = false;
                isSlow = false;
            }
        } catch (err) {
            if (navigator.onLine) {
                isServerError = true;
                isSlow = false;
            } else {
                isOffline = true;
                isServerError = false;
                isSlow = false;
            }
        }
        renderBanner();
    }

    // Window online/offline events
    window.addEventListener('offline', () => {
        isOffline = true;
        renderBanner();
    });

    window.addEventListener('online', () => {
        isOffline = false;
        renderBanner();
        checkServerHealth();
    });

    // Check on startup and repeat every 15 seconds
    checkServerHealth();
    setInterval(checkServerHealth, 15000);
}

// ==========================================
// Global Track Action Menus & Modals
// (Queue, Add to Playlist, Remove, Report)
// ==========================================

function queueTrackFromRow(target) {
    document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
        m.classList.remove('show');
        m.style.display = 'none';
    });

    if (!target) return;
    const row = target.nodeType ? (target.classList.contains('track-row') ? target : target.closest('.track-row')) : target;
    if (!row) return;

    const songId = row.getAttribute('data-song-id');
    const title = row.getAttribute('data-song-title') || row.querySelector('.track-cell-title')?.textContent?.trim() || 'Track';
    const artist = row.getAttribute('data-song-artist') || row.querySelector('.artist-pill')?.textContent?.trim() || 'Artist';
    const audioUrl = row.getAttribute('data-audio-url') || `/api/songs/${songId}/audio`;
    const coverUrl = row.getAttribute('data-cover-url') || `/api/songs/${songId}/cover`;

    const trackObj = {
        id: parseInt(songId, 10),
        title,
        artist,
        audioUrl,
        coverUrl
    };

    if (window.playerInstance) {
        window.playerInstance.addToQueue(trackObj);
        showToast(`Added "${title}" to queue.`, 'info');
    } else {
        showToast(`Added "${title}" to queue.`, 'info');
    }
}

async function openAddToPlaylistModal(target, songTitle) {
    document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
        m.classList.remove('show');
        m.style.display = 'none';
    });

    let songId = null;
    let title = songTitle || '';
    if (target && typeof target === 'object' && target.nodeType) {
        const row = target.classList.contains('track-row') ? target : target.closest('.track-row');
        if (row) {
            songId = row.getAttribute('data-song-id');
            title = row.getAttribute('data-song-title') || row.querySelector('.track-cell-title')?.textContent?.trim() || title;
        }
    } else if (typeof target === 'number' || typeof target === 'string') {
        songId = target;
    }

    if (!songId) {
        console.warn('openAddToPlaylistModal: No songId resolved from target');
        return;
    }

    const modal = document.getElementById('addToPlaylistGlobalModal');
    if (!modal) return;
    document.getElementById('addToPlaylistSongId').value = songId;
    const titleEl = document.getElementById('addToPlaylistSongTitle');
    if (titleEl) titleEl.textContent = `Select a playlist for "${title || 'Track'}":`;

    const container = document.getElementById('addToPlaylistListContainer');
    container.innerHTML = '<p style="color: var(--text-muted); text-align: center; padding: 20px;">Loading your playlists...</p>';
    modal.classList.add('show');

    try {
        const res = await fetchWithCsrf('/api/playlists');
        if (res.ok && res.data && res.data.success && Array.isArray(res.data.playlists)) {
            if (res.data.playlists.length === 0) {
                container.innerHTML = '<p style="color: var(--text-muted); text-align: center; padding: 20px;">No playlists found. Create one first!</p>';
                return;
            }
            container.innerHTML = '';
            res.data.playlists.forEach(pl => {
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'modal-playlist-btn';
                btn.innerHTML = `
                    <div style="display:flex; align-items:center; gap:10px;">
                        <span style="color:var(--blue-cyan);">✦</span>
                        <span style="font-weight:600; color:var(--text-primary);">${escapeHtml(pl.name)}</span>
                    </div>
                    <span style="font-size:0.8rem; color:var(--text-muted);">${pl.song_count || 0} tracks</span>
                `;
                btn.onclick = async () => {
                    await addSongToPlaylist(pl.id, songId);
                    closeAddToPlaylistModal();
                };
                container.appendChild(btn);
            });
        } else {
            container.innerHTML = '<p style="color: #f87171; text-align: center; padding: 20px;">Could not load playlists.</p>';
        }
    } catch (err) {
        container.innerHTML = '<p style="color: #f87171; text-align: center; padding: 20px;">Failed to load playlists.</p>';
    }
}

function closeAddToPlaylistModal() {
    const globalModal = document.getElementById('addToPlaylistGlobalModal');
    if (globalModal) globalModal.classList.remove('show');
    const localModal = document.getElementById('addToPlaylistModal');
    if (localModal) {
        localModal.style.display = 'none';
        localModal.classList.remove('show');
    }
}

async function addSongToPlaylist(playlistId, songId) {
    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/songs`, {
        method: 'POST',
        body: { song_id: songId }
    });

    if (res.ok && res.data && res.data.success) {
        showToast(res.data.message || 'Added to playlist!', 'success');
    } else {
        showToast((res.data && res.data.error) || 'Could not add to playlist.', 'error');
    }
}

function openReportSongModal(target, songTitle) {
    document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
        m.classList.remove('show');
        m.style.display = 'none';
    });

    let songId = null;
    let title = songTitle || '';
    if (target && typeof target === 'object' && target.nodeType) {
        const row = target.classList.contains('track-row') ? target : target.closest('.track-row');
        if (row) {
            songId = row.getAttribute('data-song-id');
            title = row.getAttribute('data-song-title') || row.querySelector('.track-cell-title')?.textContent?.trim() || title;
        }
    } else if (typeof target === 'number' || typeof target === 'string') {
        songId = target;
    }

    if (!songId) {
        console.warn('openReportSongModal: No songId resolved from target');
        return;
    }

    const modal = document.getElementById('reportSongGlobalModal');
    if (!modal) return;
    document.getElementById('reportSongId').value = songId;
    const titleEl = document.getElementById('reportSongTitleDisplay');
    if (titleEl) titleEl.textContent = `Reporting "${title || 'Track'}"`;
    const details = document.getElementById('reportDetailsInput');
    if (details) details.value = '';
    modal.classList.add('show');
}

function closeReportSongModal() {
    const modal = document.getElementById('reportSongGlobalModal');
    if (modal) modal.classList.remove('show');
}

async function submitReportSong(e) {
    e.preventDefault();
    const songId = document.getElementById('reportSongId').value;
    const reason = document.getElementById('reportReasonSelect').value;
    const details = document.getElementById('reportDetailsInput').value.trim();

    const submitBtn = document.getElementById('btnSubmitReport');
    if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Submitting...';
    }

    try {
        const res = await fetchWithCsrf(`/api/songs/${songId}/report`, {
            method: 'POST',
            body: { reason, details }
        });
        if (res.ok && res.data && res.data.success) {
            closeReportSongModal();
            showToast(res.data.message || 'Report submitted! Thank you.', 'success');
        } else {
            showToast((res.data && res.data.error) || 'Failed to submit report.', 'error');
        }
    } catch (err) {
        showToast('Network error while submitting report.', 'error');
    } finally {
        if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.textContent = 'Submit Report';
        }
    }
}

async function removeSongFromCurrentPlaylist(songId) {
    document.querySelectorAll('.track-menu-dropdown.show, .dropdown-menu.show').forEach(m => {
        m.classList.remove('show');
        m.style.display = 'none';
    });

    const page = document.getElementById('playlistDetailPage');
    const playlistId = page ? page.getAttribute('data-playlist-id') : null;
    if (!playlistId) {
        showToast('Playlist ID not found.', 'error');
        return;
    }

    if (!confirm('Remove track from this playlist?')) return;

    const res = await fetchWithCsrf(`/api/playlists/${playlistId}/songs/${songId}`, {
        method: 'DELETE'
    });

    if (res.ok && res.data.success) {
        showToast('Track removed from playlist.', 'info');
        const row = document.querySelector(`tr[data-song-id="${songId}"]`);
        if (row) {
            row.style.opacity = '0';
            row.style.transform = 'scale(0.95)';
            row.style.transition = 'all 0.25s ease';
            setTimeout(() => {
                row.remove();
                document.querySelectorAll('#playlistTracksTable .track-number').forEach((num, i) => {
                    num.textContent = i + 1;
                });
            }, 250);
        }
    } else {
        showToast(res.data.error || 'Could not remove track.', 'error');
    }
}

// Global Playlist Creation Modal Handlers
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

    if (res.ok && res.data && res.data.success) {
        closeCreatePlaylistModal();
        showToast(res.data.message || 'Playlist created!', 'success');
        if (res.data.playlist && res.data.playlist.id) {
            if (window.navigateTo) {
                window.navigateTo(`/playlists/${res.data.playlist.id}`);
            } else {
                window.location.href = `/playlists/${res.data.playlist.id}`;
            }
        } else {
            if (window.navigateTo) {
                window.navigateTo(window.location.href, false);
            }
        }
    } else {
        showToast((res.data && res.data.error) || 'Failed to create playlist.', 'error');
    }
}

// Global window exposure for SPA & template inline handlers
window.toggleTrackDropdown = toggleTrackDropdown;
window.toggleDropdown = toggleDropdown;
window.queueTrackFromRow = queueTrackFromRow;
window.openAddToPlaylistModal = openAddToPlaylistModal;
window.closeAddToPlaylistModal = closeAddToPlaylistModal;
window.addSongToPlaylist = addSongToPlaylist;
window.openReportSongModal = openReportSongModal;
window.closeReportSongModal = closeReportSongModal;
window.submitReportSong = submitReportSong;
window.removeSongFromCurrentPlaylist = removeSongFromCurrentPlaylist;
window.confirmDeleteSong = confirmDeleteSong;
window.openCreatePlaylistModal = openCreatePlaylistModal;
window.closeCreatePlaylistModal = closeCreatePlaylistModal;
window.submitCreatePlaylist = submitCreatePlaylist;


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
    const rawId = String(songId);
    const cleanId = rawId.replace(/^song_/, '');
    return !!(favs[cleanId] || favs['song_' + cleanId] || favs[rawId]);
}

function syncFavoritesUI() {
    const favs = getLocalFavorites();
    // Update all track heart buttons on the page
    document.querySelectorAll('.btn-track-heart, .track-heart-btn, .like-btn, .btn-hero-heart').forEach(btn => {
        const id = btn.getAttribute('data-song-id') || btn.closest('[data-song-id]')?.getAttribute('data-song-id');
        if (id && isSongFavorited(id)) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    // Update player like button
    const playerLikeBtn = document.getElementById('playerLikeBtn');
    const player = window.hybridPlayer || window.playerInstance;
    if (playerLikeBtn && player && player.currentTrack) {
        const currentId = player.currentTrack.songId || player.currentTrack.id;
        if (currentId && isSongFavorited(currentId)) {
            playerLikeBtn.classList.add('active');
        } else {
            playerLikeBtn.classList.remove('active');
        }
    }
}

async function toggleTrackFavorite(event, songId, title, artist, coverUrl, element) {
    if (event) {
        event.stopPropagation();
        event.preventDefault();
    }
    if (!songId) return;

    const rawId = String(songId);
    const cleanId = rawId.replace(/^song_/, '');
    const favs = getLocalFavorites();
    const wasFav = isSongFavorited(rawId);
    const isNowFav = !wasFav;

    if (isNowFav) {
        const record = {
            id: cleanId,
            rawId: rawId,
            title: title || 'Track',
            artist: artist || 'Unknown Artist',
            coverUrl: coverUrl || '',
            favoritedAt: new Date().toISOString()
        };
        favs[cleanId] = record;
        favs['song_' + cleanId] = record;
        favs[rawId] = record;
        showToast(`Saved "${title || 'Track'}" to Favourites`, 'success', 2500);
    } else {
        delete favs[cleanId];
        delete favs['song_' + cleanId];
        delete favs[rawId];
        showToast(`Removed from Favourites`, 'info', 2000);
    }

    saveLocalFavorites(favs);
    syncFavoritesUI();

    // Persist to user's default Favourites playlist on the server
    try {
        if (typeof fetchWithCsrf === 'function') {
            const res = await fetchWithCsrf('/api/favorites/toggle', {
                method: 'POST',
                body: { song_id: rawId }
            });
            if (res && res.data && res.data.favorited !== undefined) {
                const sId = String(res.data.song_id || cleanId);
                if (res.data.favorited) {
                    const record = { id: sId, title: title || 'Track', artist: artist || 'Unknown Artist', coverUrl: coverUrl || '' };
                    favs[sId] = record;
                    favs['song_' + sId] = record;
                    favs[rawId] = record;
                } else {
                    delete favs[sId];
                    delete favs['song_' + sId];
                    delete favs[rawId];
                }
                saveLocalFavorites(favs);
                syncFavoritesUI();
            }
        }
    } catch (err) {
        console.debug('Favourites server sync deferred:', err);
    }
}

async function fetchRemoteFavorites() {
    try {
        if (typeof fetchWithCsrf === 'function') {
            const res = await fetchWithCsrf('/api/favorites/ids', { method: 'GET' });
            if (res && res.data && Array.isArray(res.data.favorite_ids)) {
                const favs = {};
                res.data.favorite_ids.forEach(id => {
                    const sid = String(id);
                    const record = { id: id };
                    favs[sid] = record;
                    favs['song_' + sid] = record;
                });
                saveLocalFavorites(favs);
                syncFavoritesUI();
            }
        }
    } catch (e) {}
}

function togglePlayerFavorite(button) {
    const player = window.hybridPlayer || window.playerInstance;
    if (!player || !player.currentTrack) {
        showToast('No song is currently playing.', 'warning');
        return;
    }
    const track = player.currentTrack;
    const songId = track.songId || track.id;
    toggleTrackFavorite(null, songId, track.title, track.artist, track.coverUrl, button);
}

// Expose functions globally
window.toggleTheme = toggleTheme;
window.getActiveTheme = getActiveTheme;
window.updateThemeUI = updateThemeUI;
window.toggleTrackFavorite = toggleTrackFavorite;
window.togglePlayerFavorite = togglePlayerFavorite;
window.isSongFavorited = isSongFavorited;
window.syncFavoritesUI = syncFavoritesUI;
window.fetchRemoteFavorites = fetchRemoteFavorites;

// Auto-sync favorites from database on page load
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => fetchRemoteFavorites());
} else {
    fetchRemoteFavorites();
}
