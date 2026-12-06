/*
 * Spotisub dashboard core: socket connection, navigation, theme and shared
 * helpers. Vanilla JS, no jQuery, no build step.
 */
'use strict';

var spotisubSocket = null;

document.addEventListener('DOMContentLoaded', function () {
    if (document.body.classList.contains('app-body') && typeof io === 'function') {
        spotisubSocket = io();
    }
    syncThemeIcon();
    bindMenuDismissal();
});

function getSocket() {
    return spotisubSocket;
}

/* ------------------------------------------------------------- theme */

function currentTheme() {
    return document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
}

function syncThemeIcon() {
    var btn = document.getElementById('theme-toggle');
    if (!btn) {
        return;
    }
    var dark = currentTheme() === 'dark';
    btn.innerHTML = '<i class="fa fa-' + (dark ? 'sun' : 'moon') + '" aria-hidden="true"></i>';
    btn.setAttribute('aria-label', dark ? 'Switch to light mode' : 'Switch to dark mode');
    btn.setAttribute('title', dark ? 'Switch to light mode' : 'Switch to dark mode');
}

function toggleTheme() {
    var next = currentTheme() === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    try {
        localStorage.setItem('spotisub-theme', next);
    } catch (e) {
        /* storage unavailable: the choice just does not persist */
    }
    syncThemeIcon();
}

/* ----------------------------------------------------------- sidebar */

function toggleSidebar() {
    var sidebar = document.getElementById('sidebar');
    if (!sidebar) {
        return;
    }
    var open = sidebar.classList.toggle('is-open');
    var backdrop = document.querySelector('.sidebar-backdrop');
    if (open && !backdrop) {
        backdrop = document.createElement('div');
        backdrop.className = 'sidebar-backdrop';
        backdrop.addEventListener('click', closeSidebar);
        document.body.appendChild(backdrop);
    } else if (!open && backdrop) {
        backdrop.remove();
    }
}

function closeSidebar() {
    var sidebar = document.getElementById('sidebar');
    var backdrop = document.querySelector('.sidebar-backdrop');
    if (sidebar) {
        sidebar.classList.remove('is-open');
    }
    if (backdrop) {
        backdrop.remove();
    }
}

/* ------------------------------------------------------------- menus */

function closeAllMenus() {
    document.querySelectorAll('.toolbar-menu, #toolbar-root-rescan').forEach(function (el) {
        el.classList.add('nodisplay');
    });
}

function toggleMenu(id) {
    var target = document.getElementById(id);
    if (!target) {
        return;
    }
    var wasHidden = target.classList.contains('nodisplay');
    closeAllMenus();
    if (wasHidden) {
        target.classList.remove('nodisplay');
    }
}

function hideToolbarElement(elementId) {
    var element = document.getElementById(elementId);
    if (element && !element.classList.contains('nodisplay')) {
        element.classList.add('nodisplay');
    }
}

function closeRescanAlert() {
    var modal = document.getElementById('toolbar-root-rescan');
    if (modal) {
        modal.classList.add('nodisplay');
    }
}

function bindMenuDismissal() {
    document.addEventListener('click', function (event) {
        var toggle = event.target.closest('.js-menu-toggle');
        if (toggle) {
            event.preventDefault();
            toggleMenu(toggle.getAttribute('data-menu'));
            return;
        }
        if (event.target.closest('.toolbar-menu') || event.target.closest('#toolbar-root-rescan')) {
            return;
        }
        closeAllMenus();
    });

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            closeAllMenus();
            closeSidebar();
        }
    });
}

/* ------------------------------------------------------------- actions */

function callUrlAndReload(url) {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', url, true);
    xhr.onreadystatechange = function () {
        if (this.readyState === 4 && this.status === 200) {
            location.reload();
        }
    };
    xhr.send();
}

function callUrl(url) {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', url, true);
    xhr.onreadystatechange = function () {
        if (this.readyState === 4 && this.status === 206) {
            location.reload();
        }
    };
    xhr.send();
}

function downloadSong(url) {
    fetch(url, { headers: { 'Accept': 'application/json' } })
        .then(function (response) { return response.json(); })
        .then(function (data) {
            showCustomAlert(data.status === 'ok' ? 'Download' : 'Download failed',
                data.message || 'The request returned no message');
        })
        .catch(function (error) {
            console.error(error);
            showCustomAlert('Error', 'An error occurred while requesting the download');
        });
}

function searchPlaylistsResults(missing, page, limit) {
    var input = document.getElementById('text-search');
    var value = input ? input.value.trim() : '';
    if (value !== '') {
        location.href = '/playlists/' + missing + '/' + page + '/' + limit + '/spotify_song.title/1/' + encodeURIComponent(value) + '/';
    }
}

function keypressPlaylistsResults(event, missing, page, limit) {
    if (event.key === 'Enter' || event.keyCode === 13) {
        event.preventDefault();
        searchPlaylistsResults(missing, page, limit);
    }
}

/* -------------------------------------------------------------- toasts */

function showCustomAlert(title, message) {
    var host = document.getElementById('custom-alert');
    var titleEl = document.getElementById('customAlertTitle');
    var messageEl = document.getElementById('customAlertMessage');
    if (!host || !titleEl || !messageEl) {
        window.alert(title + '\n\n' + message);
        return;
    }
    titleEl.textContent = title;
    messageEl.textContent = message;
    host.classList.remove('nodisplay');
}

function hideCustomAlert() {
    var host = document.getElementById('custom-alert');
    if (host) {
        host.classList.add('nodisplay');
    }
}

/* --------------------------------------------------------- integrations */

function authenticateSpotify() {
    var btn = document.getElementById('authenticate-spotify-btn');
    var original = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = '<i class="fa fa-spinner fa-spin" aria-hidden="true"></i> Generating...';
    }

    fetch('/authenticate-spotify', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(function (response) { return response.json(); })
        .then(function (data) {
            if (data.status === 'ok' && data.auth_url) {
                window.open(data.auth_url, '_blank');
                showCustomAlert(
                    'Spotify authorization',
                    'A new tab has been opened. Complete the authorization there and you will be redirected back to Spotisub.'
                );
            } else {
                showCustomAlert('Error', data.message || 'Failed to generate the authorization URL');
            }
        })
        .catch(function (error) {
            console.error(error);
            showCustomAlert('Error', 'An error occurred while generating the authorization URL');
        })
        .finally(function () {
            if (btn) {
                btn.disabled = false;
                btn.innerHTML = original;
            }
        });
}

function checkSubsonicStatus() {
    fetch('/check-subsonic-status', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
    })
        .then(function (response) { return response.json(); })
        .then(function (data) {
            if (data.status === 'ok') {
                showCustomAlert('Subsonic server online', 'Successfully connected to the Subsonic server.\n\n' + data.message);
            } else {
                showCustomAlert(data.title || 'Subsonic server offline', data.message || 'Failed to connect to the Subsonic server');
            }
        })
        .catch(function (error) {
            console.error(error);
            showCustomAlert('Error', 'An error occurred while checking the Subsonic status');
        });
}
