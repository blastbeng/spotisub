/* Playlist page: keep the rescan icon in sync with background imports. */
'use strict';

document.addEventListener('DOMContentLoaded', function () {
    var socket = getSocket();
    var uuidInput = document.getElementById('playlist_info_uuid');
    if (!socket || !uuidInput) {
        return;
    }

    socket.on('playlist_response', function (msg) {
        var button = document.getElementById('rescan-button');
        if (!button) {
            return;
        }
        var running = false;

        if (msg && msg.status === 1 && Array.isArray(msg.uuids)) {
            running = msg.uuids.indexOf(uuidInput.value) !== -1;
        }

        button.classList.toggle('svg-fa-spin', running);
    });
});
