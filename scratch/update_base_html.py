import re

with open("templates/base.html", "r", encoding="utf-8") as f:
    content = f.read()

# 1. Update Fonts & Add Inline Theme Script
font_and_script = """    <!-- Google Fonts: Inter & Plus Jakarta Sans -->
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
    <script>
        (function() {
            try {
                var theme = localStorage.getItem('huma_theme') || 'dark';
                document.documentElement.setAttribute('data-theme', theme);
            } catch(e) {}
        })();
    </script>"""

content = re.sub(
    r'<!-- Google Fonts: Outfit -->.*?<link href="https://fonts.googleapis.com/css2\?family=Outfit:wght@[^"]*" rel="stylesheet">',
    font_and_script,
    content,
    flags=re.DOTALL
)

# 2. Add Window control dots in sidebar top island & search box & labels
sidebar_target = """        <!-- Floating Spatial Liquid Glass Sidebar -->
        <aside class="app-sidebar" id="appSidebar">
            <!-- Island 1: Navigation Controls -->
            <div class="sidebar-glass-island sidebar-top-island">
                <a href="{{ url_for('music.home') }}" class="brand-logo" id="brandLogo">
                    <div class="brand-icon-box">
                        <img src="{{ url_for('static', filename='images/16x16.png') }}" alt="Huma Logo" style="width: 24px; height: 24px; border-radius: 6px; object-fit: contain;">
                    </div>
                    <div class="brand-text-wrap">
                        <span class="brand-title">Huma</span>
                    </div>
                </a>

                <nav class="sidebar-main-nav">
                    <ul class="sidebar-nav-list">
                        <li>
                            <a href="{{ url_for('music.home') }}" class="spatial-nav-link {% if request.endpoint == 'music.home' %}active{% endif %}" id="navHome">
                                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path>
                                    <polyline points="9 22 9 12 15 12 15 22"></polyline>
                                </svg>
                                <span>Home Stage</span>
                            </a>
                        </li>
                        <li>
                            <a href="{{ url_for('music.youtube_search') }}" class="spatial-nav-link {% if request.endpoint == 'music.youtube_search' %}active{% endif %}" id="navYoutubeSearch">
                                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <circle cx="11" cy="11" r="8"></circle>
                                    <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
                                </svg>
                                <span>Explorer</span>
                            </a>
                        </li>
                    </ul>
                </nav>
            </div>"""

sidebar_replacement = """        <!-- Floating Modern Sidebar -->
        <aside class="app-sidebar" id="appSidebar">
            <!-- Island 1: Navigation Controls & Window Frame Dots -->
            <div class="sidebar-glass-island sidebar-top-island">
                <!-- Mac/Modern Window Frame Dots (Notee & Muify aesthetic) -->
                <div class="sidebar-window-dots">
                    <span class="window-dot dot-red"></span>
                    <span class="window-dot dot-yellow"></span>
                    <span class="window-dot dot-green"></span>
                </div>

                <a href="{{ url_for('music.home') }}" class="brand-logo" id="brandLogo">
                    <div class="brand-icon-box">
                        <img src="{{ url_for('static', filename='images/16x16.png') }}" alt="Huma Logo" style="width: 24px; height: 24px; border-radius: 6px; object-fit: contain;">
                    </div>
                    <div class="brand-text-wrap">
                        <span class="brand-title">Huma</span>
                    </div>
                </a>

                <div class="sidebar-search-box">
                    <a href="{{ url_for('music.youtube_search') }}" class="sidebar-search-link">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <circle cx="11" cy="11" r="8"></circle>
                            <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
                        </svg>
                        <span>Quick Search...</span>
                    </a>
                </div>

                <div class="sidebar-section-label">MENU</div>
                <nav class="sidebar-main-nav">
                    <ul class="sidebar-nav-list">
                        <li>
                            <a href="{{ url_for('music.home') }}" class="spatial-nav-link {% if request.endpoint == 'music.home' %}active{% endif %}" id="navHome">
                                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path>
                                    <polyline points="9 22 9 12 15 12 15 22"></polyline>
                                </svg>
                                <span>Home</span>
                            </a>
                        </li>
                        <li>
                            <a href="{{ url_for('music.youtube_search') }}" class="spatial-nav-link {% if request.endpoint == 'music.youtube_search' %}active{% endif %}" id="navYoutubeSearch">
                                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <circle cx="11" cy="11" r="8"></circle>
                                    <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
                                </svg>
                                <span>Explore</span>
                            </a>
                        </li>
                        <li>
                            <a href="{{ url_for('music.songs') }}" class="spatial-nav-link {% if request.endpoint == 'music.songs' %}active{% endif %}" id="navSongs">
                                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"></path>
                                    <path d="M19 10v2a7 7 0 0 1-14 0v-2"></path>
                                    <line x1="12" y1="19" x2="12" y2="22"></line>
                                </svg>
                                <span>Your Library</span>
                            </a>
                        </li>
                    </ul>
                </nav>
            </div>"""

if sidebar_target in content:
    content = content.replace(sidebar_target, sidebar_replacement)
else:
    print("Warning: sidebar_target not matched exactly")

# 3. Update Topbar
topbar_target = """            <!-- Floating Spatial Liquid Glass Topbar -->
            <header class="spatial-topbar" id="appTopbar">
                <div class="topbar-left">
                    <a href="{{ url_for('music.youtube_search') }}" class="spatial-search-capsule">
                        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
                            <circle cx="11" cy="11" r="8"></circle>
                            <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
                        </svg>
                        <span>Search tracks, artists, soundscapes...</span>
                    </a>
                </div>
                <div class="topbar-right">
                    {% if current_user %}
                        <!-- App is 100% Free - No subscription required -->
                    {% else %}
                    <a href="{{ url_for('auth.login') }}" class="btn btn-sm btn-primary">Log in</a>
                    {% endif %}
                </div>
            </header>"""

topbar_replacement = """            <!-- Floating Topbar Header -->
            <header class="spatial-topbar" id="appTopbar">
                <div class="topbar-left">
                    <div class="topbar-greeting">
                        <span class="topbar-greeting-text">
                            {% if current_user %}
                                Hi <strong>{{ current_user.name or current_user.username }}</strong> &mdash; <span>Best music for you is here!</span>
                            {% else %}
                                Welcome to <strong>Huma</strong> &mdash; <span>Modern Music Streaming</span>
                            {% endif %}
                        </span>
                    </div>
                </div>
                <div class="topbar-right">
                    <a href="{{ url_for('music.youtube_search') }}" class="spatial-search-capsule" title="Search or Explore Music">
                        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
                            <circle cx="11" cy="11" r="8"></circle>
                            <line x1="21" y1="21" x2="16.65" y2="16.65"></line>
                        </svg>
                        <span>Navigate or Search...</span>
                    </a>

                    <!-- Light / Dark Theme Switcher -->
                    <button class="topbar-btn-pill theme-toggle-btn" id="themeToggleBtn" onclick="toggleTheme()" title="Switch Light/Dark Theme" aria-label="Toggle Theme">
                        <span id="themeToggleIcon">🌙</span>
                    </button>

                    {% if current_user %}
                    <a href="{{ url_for('auth.account') }}" class="topbar-avatar-btn" title="My Account Profile">
                        {% if current_user.profile_photo %}
                            <img src="{{ url_for('auth.user_avatar', user_id=current_user.id) }}" alt="{{ current_user.username }}" class="topbar-avatar-img">
                        {% else %}
                            <div class="spatial-avatar-circle" style="width: 34px; height: 34px; font-size: 0.85rem;">
                                <span>{{ (current_user.name or current_user.username)[0]|upper }}</span>
                            </div>
                        {% endif %}
                    </a>
                    {% else %}
                    <a href="{{ url_for('auth.login') }}" class="btn btn-sm btn-primary">Log in</a>
                    {% endif %}
                </div>
            </header>"""

if topbar_target in content:
    content = content.replace(topbar_target, topbar_replacement)
else:
    print("Warning: topbar_target not matched exactly")

# 4. Add Heart Like Button in Bottom Player Bar Track Info
track_info_target = """        <!-- Track Thumbnail & Information -->
        <div class="player-track-info">
            <div class="track-artwork" id="playerArtworkContainer">
                <img src="{{ url_for('static', filename='images/default-cover.svg') }}" alt="Album Art" id="playerArtwork" class="artwork-img">
            </div>
            <div class="track-details">
                <div class="track-title-wrapper">
                    <span class="track-title" id="playerTitle" title="No song playing">No song playing</span>
                </div>
                <span class="track-artist" id="playerArtist">Select a track to begin</span>
            </div>
        </div>"""

track_info_replacement = """        <!-- Track Thumbnail & Information -->
        <div class="player-track-info">
            <div class="track-artwork" id="playerArtworkContainer">
                <img src="{{ url_for('static', filename='images/default-cover.svg') }}" alt="Album Art" id="playerArtwork" class="artwork-img">
            </div>
            <div class="track-details">
                <div class="track-title-wrapper">
                    <span class="track-title" id="playerTitle" title="No song playing">No song playing</span>
                </div>
                <span class="track-artist" id="playerArtist">Select a track to begin</span>
            </div>
            <!-- Player Heart Like / Favorite Button -->
            <button class="player-like-btn" id="playerLikeBtn" onclick="togglePlayerFavorite(this)" title="Save to Favorites" aria-label="Save to Favorites">
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" class="like-heart-icon">
                    <path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"></path>
                </svg>
            </button>
        </div>"""

if track_info_target in content:
    content = content.replace(track_info_target, track_info_replacement)
else:
    print("Warning: track_info_target not matched exactly")

with open("templates/base.html", "w", encoding="utf-8") as f:
    f.write(content)

print("templates/base.html updated successfully!")
