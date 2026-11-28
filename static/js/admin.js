/**
 * Hybrid Music Listener - Administrator System Controller
 * Handles Terminal execution, UID-targeted zero-trust operations,
 * live stream monitoring, notification blasts, backups, and feature flags.
 */

// Global state for terminal history
const terminalState = {
    history: [],
    historyIndex: -1
};

// =========================================================================
// Tab Navigation
// =========================================================================

function switchAdminTab(tabName) {
    document.querySelectorAll('.admin-tab-btn').forEach(btn => {
        btn.classList.toggle('active', btn.getAttribute('data-tab') === tabName);
    });
    document.querySelectorAll('.admin-tab-content').forEach(panel => {
        panel.classList.toggle('active', panel.id === `tabContent-${tabName}`);
    });

    if (tabName === 'streams') {
        refreshLiveStreams();
    }
}

// =========================================================================
// System Commands Terminal
// =========================================================================

async function executeTerminalCommand(cmdString) {
    const input = document.getElementById('terminalInput');
    const output = document.getElementById('terminalOutput');
    const runBtn = document.getElementById('terminalRunBtn');

    const cmd = (cmdString !== undefined ? cmdString : (input ? input.value : '')).trim();
    if (!cmd) return;

    if (input) input.value = '';

    // Handle local clear
    if (cmd.toLowerCase() === 'clear') {
        if (output) output.textContent = '=== HYBRID ZERO-TRUST TERMINAL INITIALIZED ===\nType "help" for a list of available system commands.\n\n';
        return;
    }

    // Save to history
    terminalState.history.push(cmd);
    terminalState.historyIndex = terminalState.history.length;

    // Append command to output
    if (output) {
        output.textContent += `hybrid-admin@system:~$ ${cmd}\n`;
        output.scrollTop = output.scrollHeight;
    }

    if (runBtn) runBtn.disabled = true;

    try {
        const res = await fetchWithCsrf('/admin/api/terminal/execute', {
            method: 'POST',
            body: JSON.stringify({ command: cmd })
        });

        if (runBtn) runBtn.disabled = false;

        if (output) {
            if (res.data && res.data.output) {
                output.textContent += `${res.data.output}\n\n`;
            } else if (res.data && res.data.error) {
                output.textContent += `[ERROR] ${res.data.error}\n\n`;
            } else {
                output.textContent += `[STATUS] Command completed.\n\n`;
            }
            output.scrollTop = output.scrollHeight;
        }

        // Check if redirect requested (e.g., impersonate)
        if (res.data && res.data.redirect_url) {
            setTimeout(() => {
                window.location.href = res.data.redirect_url;
            }, 800);
        }
    } catch (err) {
        if (runBtn) runBtn.disabled = false;
        if (output) {
            output.textContent += `[FATAL] Terminal communication failure: ${err.message}\n\n`;
            output.scrollTop = output.scrollHeight;
        }
    }
}

function insertTerminalQuick(cmd) {
    const input = document.getElementById('terminalInput');
    if (!input) return;
    input.value = cmd;
    input.focus();
}

// Terminal key listener (Enter and History navigation)
document.addEventListener('DOMContentLoaded', () => {
    const terminalInput = document.getElementById('terminalInput');
    if (terminalInput) {
        terminalInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                executeTerminalCommand();
            } else if (e.key === 'ArrowUp') {
                if (terminalState.history.length > 0 && terminalState.historyIndex > 0) {
                    terminalState.historyIndex--;
                    terminalInput.value = terminalState.history[terminalState.historyIndex];
                }
            } else if (e.key === 'ArrowDown') {
                if (terminalState.historyIndex < terminalState.history.length - 1) {
                    terminalState.historyIndex++;
                    terminalInput.value = terminalState.history[terminalState.historyIndex];
                } else {
                    terminalState.historyIndex = terminalState.history.length;
                    terminalInput.value = '';
                }
            }
        });
    }

    // Auto-refresh streams every 10s if on streams tab
    setInterval(() => {
        const activeTab = document.querySelector('.admin-tab-btn.active');
        if (activeTab && activeTab.getAttribute('data-tab') === 'streams') {
            refreshLiveStreams(true);
        }
    }, 10000);
});

// =========================================================================
// UID-Targeted Direct Actions
// =========================================================================

async function executeForceLogout(uid, username) {
    if (!confirm(`Instantly invalidate all sessions and log out '${username}' (UID: ${uid}) across all devices?`)) {
        return;
    }

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${uid}/force-logout`, { method: 'POST' });
        if (res.ok && res.data.success) {
            showToast(res.data.message || `All active sessions revoked for ${username}.`, 'success');
        } else {
            showToast((res.data && res.data.error) || 'Failed to force logout user.', 'error');
        }
    } catch (e) {
        showToast('Network error while forcing logout.', 'error');
    }
}

async function executeResetPassword(uid, username) {
    if (!confirm(`Generate a secure temporary password and force session invalidation for '${username}' (UID: ${uid})?`)) {
        return;
    }

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${uid}/reset-password`, { method: 'POST' });
        if (res.ok && res.data.success) {
            const pass = res.data.temporary_password;
            const modal = document.getElementById('passResetResultModal');
            if (modal) {
                document.getElementById('passResetTargetUser').textContent = username;
                document.getElementById('passResetTargetUid').textContent = uid;
                document.getElementById('passResetNewPassword').value = pass;
                modal.classList.add('show');
            } else {
                alert(`Password Reset Complete!\nUser: ${username}\nNew Temporary Password: ${pass}`);
            }
            showToast(`Password successfully reset for ${username}`, 'success');
        } else {
            showToast((res.data && res.data.error) || 'Failed to reset password.', 'error');
        }
    } catch (e) {
        showToast('Network error during password reset.', 'error');
    }
}

async function executeRefreshToken(uid, username) {
    if (!confirm(`Purge and cycle authentication tokens for '${username}' (UID: ${uid})?`)) {
        return;
    }

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${uid}/refresh-token`, { method: 'POST' });
        if (res.ok && res.data.success) {
            showToast(res.data.message || `Tokens cycled for ${username}.`, 'success');
        } else {
            showToast((res.data && res.data.error) || 'Failed to cycle tokens.', 'error');
        }
    } catch (e) {
        showToast('Network error while cycling tokens.', 'error');
    }
}

async function executeImpersonate(uid, username) {
    if (!confirm(`Enter read-only Customer Support Impersonation mode for user '${username}' (UID: ${uid})?\n\nYou will view their exact layout and playlists safely.`)) {
        return;
    }

    try {
        const res = await fetchWithCsrf(`/admin/api/impersonate/${uid}`, { method: 'POST' });
        if (res.ok && res.data.success) {
            showToast(res.data.message || `Impersonating ${username}`, 'info');
            setTimeout(() => {
                window.location.href = res.data.redirect_url || '/';
            }, 600);
        } else {
            showToast((res.data && res.data.error) || 'Failed to enter impersonation mode.', 'error');
        }
    } catch (e) {
        showToast('Network error entering impersonation mode.', 'error');
    }
}

// Direct Database Override Modal
function openDirectOverrideModal(uid, username, plan, isActive, name, email) {
    const modal = document.getElementById('directOverrideModal');
    if (!modal) return;

    document.getElementById('overrideUid').value = uid;
    document.getElementById('overrideTitleUser').textContent = `${username} (${uid})`;
    document.getElementById('overridePlan').value = plan || 'free';
    document.getElementById('overrideActive').value = isActive ? '1' : '0';
    document.getElementById('overrideName').value = name || '';
    document.getElementById('overrideEmail').value = email || '';

    modal.classList.add('show');
}

function closeDirectOverrideModal() {
    const modal = document.getElementById('directOverrideModal');
    if (modal) modal.classList.remove('show');
}

async function submitDirectOverride() {
    const uid = document.getElementById('overrideUid').value;
    const plan = document.getElementById('overridePlan').value;
    const isActive = document.getElementById('overrideActive').value === '1';
    const name = document.getElementById('overrideName').value;
    const email = document.getElementById('overrideEmail').value;

    const btn = document.getElementById('btnSubmitOverride');
    if (btn) btn.disabled = true;

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${uid}/override`, {
            method: 'POST',
            body: JSON.stringify({
                subscription_plan: plan,
                is_active: isActive ? 1 : 0,
                name: name,
                email: email
            })
        });

        if (btn) btn.disabled = false;

        if (res.ok && res.data.success) {
            closeDirectOverrideModal();
            showToast(res.data.message || 'Direct database overrides committed.', 'success');
            setTimeout(() => window.location.reload(), 800);
        } else {
            showToast((res.data && res.data.error) || 'Failed to apply overrides.', 'error');
        }
    } catch (e) {
        if (btn) btn.disabled = false;
        showToast('Network error while committing database override.', 'error');
    }
}

// =========================================================================
// Live Stream Monitoring
// =========================================================================

async function refreshLiveStreams(silent = false) {
    const container = document.getElementById('liveStreamsContainer');
    const badgeCount = document.getElementById('liveStreamCountBadge');

    try {
        const res = await fetchWithCsrf('/admin/api/streams/active', { method: 'GET' });
        if (res.ok && res.data && res.data.streams) {
            const streams = res.data.streams;
            if (badgeCount) badgeCount.textContent = `${streams.length} Active`;

            if (!container) return;

            if (streams.length === 0) {
                container.innerHTML = `
                    <div style="grid-column: 1 / -1; padding: 40px; text-align: center; color: var(--text-muted); background: var(--glass-bg); border-radius: var(--radius-md); border: 1px dashed var(--glass-border);">
                        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" style="margin-bottom: 12px; opacity: 0.5;">
                            <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"></polygon>
                            <path d="M15.54 8.46a5 5 0 0 1 0 7.07"></path>
                            <path d="M19.07 4.93a10 10 0 0 1 0 14.14"></path>
                        </svg>
                        <div style="font-weight: 700; font-size: 1.1rem; color: #fff; margin-bottom: 4px;">No Active Live Streams</div>
                        <div style="font-size: 0.88rem;">When listeners play music in their browsers or devices, real-time telemetry will appear here.</div>
                    </div>
                `;
                return;
            }

            container.innerHTML = streams.map(s => {
                const progressPct = s.duration ? Math.min(100, Math.round((s.position / s.duration) * 100)) : 0;
                return `
                    <div class="stream-card">
                        <div class="stream-card-header">
                            <span class="stream-live-pulse">
                                <span class="stream-pulse-dot"></span>
                                Streaming Live
                            </span>
                            <span style="font-size: 0.75rem; color: var(--aurora-cyan); font-family: monospace; background: rgba(56, 189, 248, 0.1); padding: 2px 8px; border-radius: 4px;">
                                ${s.latency_ms || 35}ms latency
                            </span>
                        </div>
                        <div>
                            <div style="font-weight: 700; color: #fff; font-size: 1.05rem;">${escapeHtml(s.title || 'Unknown Track')}</div>
                            <div style="font-size: 0.85rem; color: var(--text-muted);">${escapeHtml(s.artist || 'Unknown Artist')}</div>
                        </div>
                        <div class="stream-progress-track">
                            <div class="stream-progress-bar" style="width: ${progressPct}%;"></div>
                        </div>
                        <div style="display: flex; justify-content: space-between; align-items: center; font-size: 0.78rem; color: var(--text-dim); font-family: monospace;">
                            <span>UID: ${escapeHtml(s.uid || 'N/A')} (${escapeHtml(s.username || 'Listener')})</span>
                            <span>${Math.floor((s.position || 0)/60)}:${String(Math.floor((s.position || 0)%60)).padStart(2, '0')}</span>
                        </div>
                    </div>
                `;
            }).join('');

            if (!silent) showToast(`Live streams refreshed (${streams.length} connected)`, 'info');
        }
    } catch (e) {
        if (!silent) showToast('Error fetching active listener telemetry.', 'error');
    }
}

// =========================================================================
// In-App Notification Blast
// =========================================================================

async function submitNotificationBlast(e) {
    if (e) e.preventDefault();

    const targetType = document.getElementById('blastTargetType').value;
    const targetValue = document.getElementById('blastTargetValue').value.trim();
    const title = document.getElementById('blastTitle').value.trim();
    const message = document.getElementById('blastMessage').value.trim();
    const level = document.getElementById('blastLevel').value;

    const btn = document.getElementById('btnSubmitBlast');
    if (!message) {
        showToast('Blast notification message cannot be empty.', 'error');
        return;
    }

    if (btn) btn.disabled = true;

    try {
        const res = await fetchWithCsrf('/admin/api/notifications/blast', {
            method: 'POST',
            body: JSON.stringify({
                target_type: targetType,
                target_value: targetValue,
                title: title,
                message: message,
                level: level
            })
        });

        if (btn) btn.disabled = false;

        if (res.ok && res.data.success) {
            showToast(res.data.message || 'Notification blast dispatched successfully!', 'success');
            document.getElementById('blastMessage').value = '';
        } else {
            showToast((res.data && res.data.error) || 'Failed to dispatch blast.', 'error');
        }
    } catch (err) {
        if (btn) btn.disabled = false;
        showToast('Network error while dispatching notification.', 'error');
    }
}

// =========================================================================
// Feature Flag Toggles
// =========================================================================

async function toggleFeatureFlag(flagKey, isChecked) {
    try {
        const res = await fetchWithCsrf('/admin/api/feature-flags', {
            method: 'POST',
            body: JSON.stringify({ key: flagKey, is_enabled: isChecked })
        });

        if (res.ok && res.data.success) {
            showToast(`Feature flag '${flagKey}' is now ${isChecked ? 'ENABLED' : 'DISABLED'}.`, 'success');
        } else {
            showToast('Failed to toggle feature flag.', 'error');
        }
    } catch (e) {
        showToast('Network error toggling feature flag.', 'error');
    }
}

// =========================================================================
// System Backup Manager
// =========================================================================

async function triggerCreateBackup() {
    const btn = document.getElementById('btnCreateBackup');
    const label = document.getElementById('backupBtnLabel');

    if (!confirm("Create a full archive of backend code, SQLite database, and all uploaded audio tracks?\n\nNote: Any previous backup archive will be safely deleted.")) {
        return;
    }

    if (btn) btn.disabled = true;
    if (label) label.textContent = 'Archiving System & Songs (Compressing ZIP)...';

    try {
        const res = await fetchWithCsrf('/admin/api/backup/create', { method: 'POST' });
        if (res.ok && res.data.success) {
            showToast(res.data.message, 'success');
            const b = res.data.backup;
            document.getElementById('backupFileName').textContent = b.filename;
            document.getElementById('backupFileSize').textContent = `${b.size_mb} MB`;
            document.getElementById('backupDownloadWrap').style.display = 'inline-flex';
        } else {
            showToast((res.data && res.data.error) || 'Backup failed.', 'error');
        }
    } catch (e) {
        showToast('Network error during system backup creation.', 'error');
    } finally {
        if (btn) btn.disabled = false;
        if (label) label.textContent = 'Create Full System Backup';
    }
}

// =========================================================================
// Recommendation Overrides
// =========================================================================

async function submitRecommendationOverride(e) {
    if (e) e.preventDefault();

    const targetType = document.getElementById('recTargetType').value;
    const targetValue = document.getElementById('recTargetValue').value.trim();
    const weight = parseFloat(document.getElementById('recWeight').value) || 1.0;
    const notes = document.getElementById('recNotes').value.trim();

    if (!targetValue) {
        showToast('Please enter a track name, artist, or genre.', 'error');
        return;
    }

    try {
        const res = await fetchWithCsrf('/admin/api/recommendation-overrides', {
            method: 'POST',
            body: JSON.stringify({
                target_type: targetType,
                target_value: targetValue,
                weight_multiplier: weight,
                notes: notes
            })
        });

        if (res.ok && res.data.success) {
            showToast(res.data.message || 'Recommendation override saved.', 'success');
            setTimeout(() => window.location.reload(), 800);
        } else {
            showToast((res.data && res.data.error) || 'Failed to save override.', 'error');
        }
    } catch (e) {
        showToast('Network error saving recommendation override.', 'error');
    }
}

async function deleteRecommendationOverride(ruleId) {
    if (!confirm('Remove this recommendation override rule?')) return;

    try {
        const res = await fetchWithCsrf('/admin/api/recommendation-overrides', {
            method: 'DELETE',
            body: JSON.stringify({ id: ruleId })
        });

        if (res.ok && res.data.success) {
            showToast('Override rule deleted.', 'success');
            const row = document.getElementById(`recRow-${ruleId}`);
            if (row) row.remove();
        } else {
            showToast('Failed to delete override rule.', 'error');
        }
    } catch (e) {
        showToast('Network error deleting override rule.', 'error');
    }
}

// =========================================================================
// Existing User Management & Plan Dropdowns
// =========================================================================

function promptDeleteUser(userId, username, trackCount) {
    const modal = document.getElementById('deleteUserModal');
    if (!modal) return;

    document.getElementById('deleteTargetUserId').value = userId;
    document.getElementById('deleteTargetUsername').textContent = username;
    document.getElementById('deleteTargetTracks').textContent = trackCount;

    modal.classList.add('show');
}

function closeDeleteUserModal() {
    const modal = document.getElementById('deleteUserModal');
    if (modal) modal.classList.remove('show');
}

async function executeDeleteUser() {
    const userId = document.getElementById('deleteTargetUserId').value;
    const btn = document.getElementById('btnConfirmDeleteUser');

    if (!userId) return;
    btn.disabled = true;
    btn.textContent = 'Purging user and files...';

    const res = await fetchWithCsrf(`/admin/api/users/${userId}`, { method: 'DELETE' });
    btn.disabled = false;
    btn.textContent = 'Confirm Deletion';

    if (res.ok && res.data.success) {
        closeDeleteUserModal();
        showToast(res.data.message || 'User and all assets permanently purged.', 'success');

        const row = document.getElementById(`userRow-${userId}`);
        if (row) {
            row.style.opacity = '0';
            row.style.transform = 'scale(0.95)';
            row.style.transition = 'all 0.3s ease';
            setTimeout(() => row.remove(), 300);
        }

        const metricUsers = document.getElementById('metricTotalUsers');
        if (metricUsers) {
            const cur = parseInt(metricUsers.textContent) || 1;
            metricUsers.textContent = Math.max(0, cur - 1);
        }
    } else {
        showToast((res.data && res.data.error) || 'Failed to delete user.', 'error');
    }
}

async function changeUserPlan(userId, newPlan, username) {
    const dropdown = document.getElementById(`planSelect-${userId}`);
    if (dropdown) dropdown.disabled = true;

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${userId}/subscription`, {
            method: 'POST',
            body: JSON.stringify({ plan: newPlan })
        });

        if (dropdown) dropdown.disabled = false;

        if (res.ok && res.data.success) {
            const assignedPlan = res.data.subscription_plan || newPlan;
            showToast(res.data.message || `Plan updated for ${username}`, 'success');

            const badge = document.getElementById(`subBadge-${userId}`);
            if (badge) {
                if (assignedPlan === 'plan_129') {
                    badge.className = 'badge badge-vip';
                    badge.textContent = '👑 VIP PRO (₹129)';
                } else if (assignedPlan === 'plan_59') {
                    badge.className = 'badge badge-subscribed';
                    badge.textContent = '⭐ STANDARD (₹59)';
                } else {
                    badge.className = 'badge badge-free';
                    badge.textContent = 'FREE (500 MB)';
                }
            }
        } else {
            showToast((res.data && res.data.error) || 'Failed to update plan.', 'error');
        }
    } catch (err) {
        if (dropdown) dropdown.disabled = false;
        showToast('Network error while updating user plan.', 'error');
    }
}

async function toggleUserStatus(userId, uid) {
    const btn = document.getElementById(`btnStatusToggle-${userId}`);
    if (btn) btn.disabled = true;

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${userId}/status`, {
            method: 'POST'
        });

        if (btn) btn.disabled = false;

        if (res.ok && res.data.success) {
            const isActive = res.data.is_active;
            showToast(res.data.message, 'success');

            const badge = document.getElementById(`statusBadge-${userId}`);
            if (badge) {
                if (isActive) {
                    badge.className = 'badge badge-subscribed';
                    badge.textContent = 'ACTIVE';
                } else {
                    badge.className = 'badge badge-danger';
                    badge.textContent = 'DEACTIVATED';
                }
            }

            if (btn) {
                btn.textContent = isActive ? 'Deactivate' : 'Reactivate';
            }
        } else {
            showToast((res.data && res.data.error) || 'Failed to update user status.', 'error');
        }
    } catch (err) {
        if (btn) btn.disabled = false;
        showToast('Network error while updating user status.', 'error');
    }
}

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}
