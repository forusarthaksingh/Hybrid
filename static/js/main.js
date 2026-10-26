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

// Action dropdown menu handler
function toggleDropdown(button) {
    // Close other open dropdowns
    document.querySelectorAll('.dropdown-menu.show').forEach(m => {
        if (m !== button.nextElementSibling) m.classList.remove('show');
    });
    const menu = button.nextElementSibling;
    if (menu) menu.classList.toggle('show');
}

// Close dropdowns when clicking outside
document.addEventListener('click', (e) => {
    if (!e.target.closest('.action-dropdown-wrapper')) {
        document.querySelectorAll('.dropdown-menu.show').forEach(m => m.classList.remove('show'));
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
async function confirmDeleteSong(songId, songTitle) {
    if (!confirm(`Are you sure you want to delete "${songTitle}"? This will permanently remove the audio file.`)) {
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
    const targetUrl = new URL(url, window.location.origin);

    // Bypass SPA navigation for logout or non-app targets
    if (targetUrl.pathname.includes('/logout')) {
        window.location.href = targetUrl.href;
        return;
    }

    const currentContent = document.querySelector('.content-wrapper');
    if (!currentContent) {
        window.location.href = targetUrl.href;
        return;
    }

    isNavigating = true;
    currentContent.style.opacity = '0.5';
    currentContent.style.transition = 'opacity 0.15s ease';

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
            window.location.href = targetUrl.href;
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
        const newContent = doc.querySelector('.content-wrapper');
        if (newContent) {
            currentContent.innerHTML = newContent.innerHTML;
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

        // Update active class on sidebar navigation links
        const targetPath = targetUrl.pathname;
        document.querySelectorAll('.sidebar-nav .nav-item').forEach(link => {
            const linkPath = new URL(link.href, window.location.origin).pathname;
            if (linkPath === targetPath || (linkPath !== '/' && targetPath.startsWith(linkPath))) {
                link.classList.add('active');
            } else {
                link.classList.remove('active');
            }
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

        // Initialize page-specific behaviors if applicable
        if (typeof initAudioUpload === 'function') {
            initAudioUpload();
        }
        if (typeof initYoutubeSearch === 'function') {
            initYoutubeSearch();
        }

        document.dispatchEvent(new CustomEvent('page:navigated', { detail: { url: targetUrl.href } }));

    } catch (err) {
        console.error('Seamless navigation error, falling back to full load:', err);
        window.location.href = targetUrl.href;
    } finally {
        currentContent.style.opacity = '1';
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
