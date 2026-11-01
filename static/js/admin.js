/**
 * Hybrid Music Listener - Administrator Panel JavaScript
 * Handles user management, atomic account purging, and subscription plan grants.
 */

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

        // Remove row from table
        const row = document.getElementById(`userRow-${userId}`);
        if (row) {
            row.style.opacity = '0';
            row.style.transform = 'scale(0.95)';
            row.style.transition = 'all 0.3s ease';
            setTimeout(() => row.remove(), 300);
        }

        // Decrement metric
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

async function toggleUserSubscription(userId, grant, username) {
    const btn = document.getElementById(`btnSubToggle-${userId}`);
    if (btn) {
        btn.disabled = true;
        btn.textContent = grant ? 'Granting...' : 'Revoking...';
    }

    try {
        const res = await fetchWithCsrf(`/admin/api/users/${userId}/subscription`, {
            method: 'POST',
            body: JSON.stringify({ is_subscribed: grant })
        });

        if (res.ok && res.data.success) {
            const isSubscribed = res.data.is_subscribed;
            const assignedPlan = res.data.subscription_plan || (isSubscribed ? 'plan_59' : 'free');
            showToast(res.data.message, 'success');

            // Update plan cell badge
            const badge = document.getElementById(`subBadge-${userId}`);
            if (badge) {
                if (assignedPlan === 'plan_129') {
                    badge.className = 'badge badge-vip';
                    badge.textContent = '👑 VIP PRO (₹129)';
                } else if (isSubscribed) {
                    badge.className = 'badge badge-subscribed';
                    badge.textContent = '⭐ STANDARD (₹59)';
                } else {
                    badge.className = 'badge badge-free';
                    badge.textContent = 'FREE (500 MB)';
                }
            }

            // Sync plan select if present
            const dropdown = document.getElementById(`planSelect-${userId}`);
            if (dropdown) {
                dropdown.value = assignedPlan;
            }

            // Update action button if present
            if (btn) {
                btn.disabled = false;
                if (isSubscribed) {
                    btn.className = 'btn btn-sm btn-sub-toggle btn-sub-revoke';
                    btn.textContent = 'Revoke Subscription';
                    btn.onclick = () => toggleUserSubscription(userId, false, username);
                } else {
                    btn.className = 'btn btn-sm btn-sub-toggle btn-sub-grant';
                    btn.textContent = 'Grant Standard (₹59)';
                    btn.onclick = () => toggleUserSubscription(userId, true, username);
                }
            }
        } else {
            showToast((res.data && res.data.error) || 'Failed to update subscription.', 'error');
            if (btn) {
                btn.disabled = false;
                btn.textContent = grant ? 'Grant Standard' : 'Revoke';
            }
        }
    } catch (err) {
        showToast('Network error while updating subscription.', 'error');
        if (btn) {
            btn.disabled = false;
            btn.textContent = grant ? 'Grant Standard' : 'Revoke';
        }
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
                    badge.className = 'badge badge-success';
                    badge.textContent = 'ACTIVE';
                } else {
                    badge.className = 'badge badge-danger';
                    badge.textContent = 'DEACTIVATED';
                }
            }

            if (btn) {
                if (isActive) {
                    btn.className = 'btn btn-sm btn-warning-outline';
                    btn.textContent = 'Deactivate';
                } else {
                    btn.className = 'btn btn-sm btn-success-outline';
                    btn.textContent = 'Reactivate';
                }
            }
        } else {
            showToast((res.data && res.data.error) || 'Failed to update user status.', 'error');
        }
    } catch (err) {
        if (btn) btn.disabled = false;
        showToast('Network error while updating user status.', 'error');
    }
}
