import os

# 1. Update static/css/style.css with the complete rules for the modern dashboard, hero bento, 2-column grid, albums grid, artists row, and right sidebar
css_to_add = """

/* ==========================================================================
   COMPLETE MODERN DASHBOARD & 2-COLUMN LAYOUT RULES (Notee & Muify)
   ========================================================================== */

/* Topbar Header & Elements */
.spatial-topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    height: var(--topbar-height, 68px);
    padding: 0 4px;
    margin-bottom: 24px;
    border-bottom: 1px solid var(--border-subtle);
}

.topbar-left {
    display: flex;
    align-items: center;
    gap: 16px;
}

.topbar-right {
    display: flex;
    align-items: center;
    gap: 14px;
    margin-left: auto;
}

.spatial-search-capsule {
    display: flex;
    align-items: center;
    gap: 10px;
    background: var(--bg-input);
    border: 1px solid var(--border-subtle);
    border-radius: var(--radius-pill);
    padding: 8px 18px;
    color: var(--text-muted);
    font-size: 0.88rem;
    min-width: 220px;
    transition: var(--trans-fast);
}

.spatial-search-capsule:hover {
    border-color: var(--primary-violet);
    color: var(--text-primary);
}

.topbar-btn-pill {
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1rem;
    color: var(--text-primary);
    cursor: pointer;
    transition: var(--trans-fast);
    flex-shrink: 0;
}

.topbar-btn-pill:hover {
    background: var(--bg-card-hover);
    border-color: var(--primary-violet);
    transform: scale(1.05);
}

.topbar-avatar-btn {
    width: 36px;
    height: 36px;
    border-radius: 50%;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 2px solid var(--border-subtle);
    flex-shrink: 0;
    transition: var(--trans-fast);
}

.topbar-avatar-btn:hover {
    border-color: var(--primary-violet);
    transform: scale(1.05);
}

.topbar-avatar-img {
    width: 36px;
    height: 36px;
    max-width: 36px;
    max-height: 36px;
    border-radius: 50%;
    object-fit: cover;
    display: block;
}

/* Dashboard Greeting Row & Category Pills */
.dash-greeting-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 24px;
    flex-wrap: wrap;
    gap: 16px;
}

.dash-greeting-box {
    display: flex;
    align-items: center;
    gap: 14px;
}

.dash-greeting-avatar {
    width: 48px;
    height: 48px;
    border-radius: 50%;
    overflow: hidden;
    flex-shrink: 0;
    border: 2px solid var(--border-subtle);
    background: var(--grad-primary);
    display: flex;
    align-items: center;
    justify-content: center;
}

.dash-greeting-avatar img {
    width: 48px;
    height: 48px;
    max-width: 48px;
    max-height: 48px;
    border-radius: 50%;
    object-fit: cover;
    display: block;
}

.dash-greeting-texts {
    display: flex;
    flex-direction: column;
}

.dash-greeting-sub {
    font-size: 0.85rem;
    color: var(--text-muted);
    font-weight: 500;
}

.dash-greeting-title {
    font-size: 1.5rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: var(--text-primary);
}

.dash-pills-row {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
}

.dash-pill {
    padding: 7px 16px;
    border-radius: var(--radius-pill);
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    font-size: 0.84rem;
    font-weight: 600;
    cursor: pointer;
    transition: var(--trans-fast);
}

.dash-pill:hover {
    background: var(--bg-card-hover);
    color: var(--text-primary);
}

.dash-pill.active {
    background: var(--primary-violet);
    color: #FFFFFF;
    border-color: var(--primary-violet);
    box-shadow: 0 4px 12px rgba(139, 92, 246, 0.4);
}

/* 2-Column Responsive Dashboard Layout */
.dash-layout-grid, .dashboard-stage-grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 320px;
    gap: 28px;
    align-items: start;
}

@media (max-width: 1140px) {
    .dash-layout-grid, .dashboard-stage-grid {
        grid-template-columns: 1fr;
    }
}

.dash-main-col, .dashboard-main-col {
    display: flex;
    flex-direction: column;
    min-width: 0;
}

.dash-side-col, .dashboard-side-col {
    display: flex;
    flex-direction: column;
    gap: 20px;
    min-width: 0;
}

/* Section Header Rows */
.section-header-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 16px;
}

.section-title {
    font-size: 1.25rem;
    font-weight: 800;
    letter-spacing: -0.01em;
    color: var(--text-primary);
}

.section-sub {
    font-size: 0.82rem;
    color: var(--text-muted);
}

.btn-section-link, .section-see-all {
    font-size: 0.82rem;
    font-weight: 600;
    color: var(--text-muted);
    background: var(--bg-card);
    border: 1px solid var(--border-subtle);
    padding: 4px 12px;
    border-radius: var(--radius-pill);
    transition: var(--trans-fast);
}

.btn-section-link:hover, .section-see-all:hover {
    color: var(--primary-violet);
    border-color: var(--primary-violet);
}

/* Hero Bento: Album of the Day (Image 2) */
.album-day-hero {
    width: 100%;
}

.hero-bento-card {
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--radius-lg);
    padding: 22px 24px;
    display: flex;
    flex-direction: column;
    gap: 14px;
    position: relative;
    overflow: hidden;
    box-shadow: var(--shadow-md);
    background-image: radial-gradient(circle at 80% 20%, rgba(139, 92, 246, 0.15) 0%, transparent 60%);
}

.hero-bento-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.hero-tag {
    font-size: 0.72rem;
    font-weight: 800;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--primary-violet);
    display: block;
}

.hero-meta-sub {
    font-size: 0.78rem;
    color: var(--text-muted);
}

.hero-brand-mark {
    font-size: 0.82rem;
    font-weight: 800;
    color: var(--text-dim);
    letter-spacing: 0.05em;
}

.hero-bento-visual {
    width: 100%;
    display: flex;
    justify-content: center;
    align-items: center;
    padding: 6px 0;
}

.hero-cover-preview {
    width: 100%;
    max-width: 440px;
    height: 190px;
    border-radius: var(--radius-md);
    overflow: hidden;
    position: relative;
    cursor: pointer;
    box-shadow: var(--shadow-lg);
    background: var(--bg-card-hover);
}

.hero-art-img {
    width: 100%;
    height: 100%;
    max-width: 100%;
    max-height: 100%;
    object-fit: cover;
    display: block;
    transition: transform var(--trans-smooth);
}

.hero-cover-preview:hover .hero-art-img {
    transform: scale(1.03);
}

.hero-play-pulse {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    background: rgba(0, 0, 0, 0.35);
    opacity: 0;
    transition: var(--trans-fast);
    color: #FFFFFF;
}

.hero-cover-preview:hover .hero-play-pulse {
    opacity: 1;
}

.hero-play-pulse svg {
    filter: drop-shadow(0 4px 12px rgba(0, 0, 0, 0.6));
}

.hero-bento-footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.hero-footer-meta {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
}

.hero-album-title {
    font-size: 1.30rem;
    font-weight: 800;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 400px;
}

.hero-album-artist {
    font-size: 0.84rem;
    color: var(--text-muted);
}

.btn-hero-heart {
    width: 40px;
    height: 40px;
    border-radius: 50%;
    background: var(--bg-input);
    border: 1px solid var(--border-subtle);
    color: var(--text-muted);
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    transition: var(--trans-fast);
    flex-shrink: 0;
}

.btn-hero-heart:hover, .btn-hero-heart.active {
    color: #EC4899;
    background: rgba(236, 72, 153, 0.12);
    border-color: rgba(236, 72, 153, 0.3);
}

.btn-hero-heart.active svg {
    fill: #EC4899;
}

/* Albums of the Week Grid (2x2 / 4 Cards) */
.albums-week-grid, .albums-grid {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 16px;
}

@media (max-width: 900px) {
    .albums-week-grid, .albums-grid {
        grid-template-columns: repeat(2, 1fr);
    }
}

.album-card, .music-card {
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--radius-md);
    padding: 12px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    transition: var(--trans-fast);
    cursor: pointer;
    position: relative;
    min-width: 0;
}

.album-card:hover, .music-card:hover {
    background: var(--bg-card-hover);
    border-color: var(--border-highlight);
    transform: translateY(-2px);
    box-shadow: var(--shadow-md);
}

.album-card-art-box, .music-card-thumb {
    width: 100%;
    aspect-ratio: 1 / 1;
    max-height: 180px;
    border-radius: var(--radius-sm);
    overflow: hidden;
    position: relative;
    background: var(--bg-card-hover);
}

.album-card-img, .music-card-thumb img {
    width: 100%;
    height: 100%;
    max-height: 180px;
    object-fit: cover;
    display: block;
    transition: transform var(--trans-smooth);
}

.album-card:hover .album-card-img, .music-card:hover .music-card-thumb img {
    transform: scale(1.05);
}

.album-card-play-btn, .music-card-play-btn {
    position: absolute;
    bottom: 8px;
    right: 8px;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: var(--primary-violet);
    color: #FFFFFF;
    display: flex;
    align-items: center;
    justify-content: center;
    opacity: 0;
    transform: scale(0.85);
    transition: var(--trans-fast);
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.5);
    border: none;
}

.album-card:hover .album-card-play-btn, .music-card:hover .music-card-play-btn {
    opacity: 1;
    transform: scale(1);
}

.album-card-huma-badge {
    position: absolute;
    top: 6px;
    left: 6px;
    font-size: 0.65rem;
    font-weight: 800;
    background: rgba(0, 0, 0, 0.6);
    color: #FFFFFF;
    padding: 2px 6px;
    border-radius: 4px;
    backdrop-filter: blur(4px);
}

.album-card-meta, .music-card-info {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
}

.album-card-title, .music-card-title {
    font-size: 0.88rem;
    font-weight: 700;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.album-card-artist, .music-card-sub {
    font-size: 0.76rem;
    color: var(--text-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

/* Popular Artists Horizontal Row (Image 1) */
.artists-circle-row, .popular-artists-row {
    display: flex !important;
    flex-direction: row !important;
    align-items: center;
    gap: 24px;
    overflow-x: auto;
    padding: 6px 0 12px 0;
}

.artist-circle-item {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    cursor: pointer;
    flex-shrink: 0;
    transition: var(--trans-fast);
}

.artist-circle-item:hover {
    transform: translateY(-2px);
}

.artist-circle-avatar, .artist-avatar-frame {
    width: 68px;
    height: 68px;
    border-radius: 50%;
    overflow: hidden;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #FFFFFF;
    font-weight: 700;
    font-size: 0.95rem;
    box-shadow: var(--shadow-sm);
    border: 2px solid var(--border-subtle);
    transition: var(--trans-fast);
}

.artist-circle-item:hover .artist-circle-avatar,
.artist-circle-item:hover .artist-avatar-frame {
    border-color: var(--primary-violet);
    box-shadow: 0 0 16px rgba(139, 92, 246, 0.4);
}

.artist-circle-name, .artist-name {
    font-size: 0.80rem;
    font-weight: 600;
    color: var(--text-secondary);
    white-space: nowrap;
    text-align: center;
}

/* Right Column Widgets */
.side-widget-card, .widget-card {
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--radius-md);
    padding: 18px;
    box-shadow: var(--shadow-sm);
}

.side-widget-header, .widget-header-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 14px;
}

.side-widget-title, .widget-title {
    font-size: 0.96rem;
    font-weight: 800;
    color: var(--text-primary);
}

.side-widget-link {
    font-size: 0.78rem;
    font-weight: 600;
    color: var(--text-muted);
}

.side-widget-link:hover {
    color: var(--primary-violet);
}

.side-playlists-list, .side-recents-list, .widget-items-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
}

.side-playlist-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 6px;
    border-radius: var(--radius-sm);
    cursor: pointer;
    transition: var(--trans-fast);
}

.side-playlist-item:hover {
    background: var(--bg-card-hover);
}

.side-playlist-icon {
    width: 36px;
    height: 36px;
    border-radius: var(--radius-xs);
    background: var(--lavender-subtle);
    color: var(--primary-violet);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}

.side-playlist-meta {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
}

.side-playlist-name {
    font-size: 0.85rem;
    font-weight: 700;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.side-playlist-count {
    font-size: 0.74rem;
    color: var(--text-muted);
}

.btn-side-quick-play {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--bg-input);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    transition: var(--trans-fast);
}

.side-playlist-item:hover .btn-side-quick-play {
    background: var(--primary-violet);
    color: #FFFFFF;
    border-color: var(--primary-violet);
}

.side-recent-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 6px;
    border-radius: var(--radius-sm);
    transition: var(--trans-fast);
}

.side-recent-item:hover {
    background: var(--bg-card-hover);
}

.side-recent-art {
    width: 38px;
    height: 38px;
    border-radius: var(--radius-xs);
    object-fit: cover;
    flex-shrink: 0;
    background: var(--bg-card-hover);
}

.side-recent-meta {
    display: flex;
    flex-direction: column;
    min-width: 0;
    flex: 1;
}

.side-recent-title {
    font-size: 0.84rem;
    font-weight: 600;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.side-recent-artist {
    font-size: 0.72rem;
    color: var(--text-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.side-recent-play-btn {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--bg-input);
    border: 1px solid var(--border-subtle);
    color: var(--text-secondary);
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    transition: var(--trans-fast);
}

.side-recent-item:hover .side-recent-play-btn {
    background: var(--primary-violet);
    color: #FFFFFF;
    border-color: var(--primary-violet);
}

/* Side Promo / Stat Card ("Make Every Beat Count") */
.side-stat-promo-card {
    background: var(--grad-hero);
    border: 1px solid var(--border-card);
    border-radius: var(--radius-md);
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 16px;
    box-shadow: var(--shadow-sm);
}

.side-promo-title {
    font-size: 1.05rem;
    font-weight: 800;
    color: var(--text-primary);
    margin-bottom: 4px;
}

.side-promo-desc {
    font-size: 0.80rem;
    color: var(--text-secondary);
    line-height: 1.4;
    margin-bottom: 12px;
}

.btn-promo-action {
    display: inline-block;
    padding: 8px 16px;
    border-radius: var(--radius-pill);
    background: var(--primary-violet);
    color: #FFFFFF;
    font-size: 0.80rem;
    font-weight: 700;
    text-align: center;
    box-shadow: 0 4px 12px rgba(139, 92, 246, 0.35);
    transition: var(--trans-fast);
}

.btn-promo-action:hover {
    background: var(--primary-violet-hover);
    transform: translateY(-1px);
}

.side-promo-stats-grid {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 8px;
    padding-top: 12px;
    border-top: 1px solid var(--border-subtle);
}

.stat-col {
    display: flex;
    flex-direction: column;
    align-items: center;
    text-align: center;
}

.stat-num {
    font-size: 1.05rem;
    font-weight: 800;
    color: var(--text-primary);
}

.stat-lbl {
    font-size: 0.68rem;
    color: var(--text-muted);
    text-transform: uppercase;
    letter-spacing: 0.05em;
}

/* Daily Mix Tracks Table */
.tracks-table-container {
    background: var(--bg-card);
    border: 1px solid var(--border-card);
    border-radius: var(--radius-md);
    overflow: hidden;
    box-shadow: var(--shadow-sm);
}

.tracks-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.88rem;
}

.tracks-table th {
    padding: 12px 14px;
    text-align: left;
    color: var(--text-muted);
    font-size: 0.76rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    border-bottom: 1px solid var(--border-subtle);
}

.tracks-table td {
    padding: 10px 14px;
    border-bottom: 1px solid var(--border-subtle);
    vertical-align: middle;
}

.tracks-table tr:last-child td {
    border-bottom: none;
}

.track-row {
    transition: background-color var(--trans-fast);
}

.track-row:hover {
    background-color: var(--bg-card-hover);
}

.track-play-btn {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--bg-input);
    color: var(--text-primary);
    display: flex;
    align-items: center;
    justify-content: center;
    margin: 0 auto;
    transition: var(--trans-fast);
    border: none;
}

.track-row:hover .track-play-btn {
    background: var(--primary-violet);
    color: #FFFFFF;
}

.track-title-cell {
    display: flex;
    align-items: center;
    gap: 12px;
}

.track-cell-art {
    width: 40px;
    height: 40px;
    max-width: 40px;
    max-height: 40px;
    border-radius: var(--radius-xs);
    object-fit: cover;
    flex-shrink: 0;
    background: var(--bg-card-hover);
    display: block;
}

.track-cell-info {
    display: flex;
    flex-direction: column;
    min-width: 0;
}

.track-cell-title {
    font-weight: 600;
    color: var(--text-primary);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 320px;
}

.track-cell-artist {
    font-size: 0.76rem;
    color: var(--text-muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.track-cell-album {
    color: var(--text-muted);
    font-size: 0.82rem;
}

.track-cell-duration {
    color: var(--text-muted);
    font-variant-numeric: tabular-nums;
    font-size: 0.82rem;
}

.btn-track-heart {
    background: transparent;
    border: none;
    color: var(--text-muted);
    cursor: pointer;
    padding: 6px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    margin: 0 auto;
    transition: var(--trans-fast);
}

.btn-track-heart:hover, .btn-track-heart.active {
    color: #EC4899;
}

.btn-track-heart.active svg {
    fill: #EC4899;
    stroke: #EC4899;
}

.btn-track-more {
    background: transparent;
    border: none;
    color: var(--text-muted);
    cursor: pointer;
    padding: 6px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    margin: 0 auto;
    transition: var(--trans-fast);
}

.btn-track-more:hover {
    color: var(--text-primary);
    background: var(--bg-card-hover);
}

.track-menu-wrapper {
    position: relative;
    display: inline-block;
}

.track-menu-dropdown {
    position: absolute;
    top: calc(100% + 4px);
    right: 0;
    min-width: 180px;
    background: var(--bg-modal);
    border: 1px solid var(--border-card);
    border-radius: var(--radius-sm);
    box-shadow: var(--shadow-lg);
    z-index: 1000;
    display: none;
    flex-direction: column;
    padding: 6px;
    gap: 2px;
}

.track-menu-dropdown.show {
    display: flex;
}

.track-menu-dropdown .dropdown-item {
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 8px 12px;
    border-radius: var(--radius-xs);
    font-size: 0.82rem;
    font-weight: 500;
    color: var(--text-secondary);
    text-align: left;
    transition: var(--trans-fast);
    width: 100%;
    background: none;
    border: none;
}

.track-menu-dropdown .dropdown-item:hover {
    background: var(--bg-card-hover);
    color: var(--text-primary);
}

.track-menu-dropdown .dropdown-danger:hover {
    color: #EF4444;
    background: rgba(239, 68, 68, 0.1);
}
"""

with open("static/css/style.css", "r", encoding="utf-8") as f:
    orig_css = f.read()

with open("static/css/style.css", "w", encoding="utf-8") as f:
    f.write(orig_css + "\n" + css_to_add)

print("static/css/style.css updated with complete rules!")
