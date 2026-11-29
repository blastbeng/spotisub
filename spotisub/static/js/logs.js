/* Logs page: colour by level and follow the tail over socket.io. */
'use strict';

function logLevel(message) {
    if (message.indexOf(' ERROR ') !== -1) {
        return 'log-error';
    }
    if (message.indexOf(' WARNING ') !== -1 || message.indexOf(' WARN ') !== -1) {
        return 'log-warning';
    }
    if (message.indexOf(' INFO ') !== -1) {
        return 'log-info';
    }
    if (message.indexOf(' DEBUG ') !== -1) {
        return 'log-debug';
    }
    return 'log-default';
}

function applyLogClass(node) {
    node.className = logLevel(node.textContent || '');
}

function scrollLogsToBottom() {
    var box = document.getElementById('output-log-div');
    if (box) {
        box.scrollTop = box.scrollHeight;
    }
}

function appendLog(message) {
    var list = document.getElementById('output-log');
    if (!list) {
        return;
    }
    var box = document.getElementById('output-log-div');
    var atBottom = box ? (box.scrollHeight - box.scrollTop - box.clientHeight) < 40 : true;

    var item = document.createElement('li');
    item.className = logLevel(message);
    item.appendChild(document.createTextNode(message));
    list.appendChild(item);

    if (atBottom) {
        scrollLogsToBottom();
    }
}

document.addEventListener('DOMContentLoaded', function () {
    var list = document.getElementById('output-log');
    if (list) {
        Array.prototype.forEach.call(list.getElementsByTagName('li'), applyLogClass);
    }
    scrollLogsToBottom();

    var socket = getSocket();
    if (!socket) {
        return;
    }

    socket.on('log_response', function (msg) {
        if (msg && Number(msg.status) === 1) {
            appendLog(msg.data);
        }
    });
});
