/* Tasks page: swap the spinner when a job starts or stops. */
'use strict';

document.addEventListener('DOMContentLoaded', function () {
    var socket = getSocket();
    if (!socket) {
        return;
    }

    socket.on('tasks_response', function (tasks) {
        if (!Array.isArray(tasks)) {
            return;
        }
        tasks.forEach(function (task) {
            var icon = document.getElementById('spinner_' + task.id);
            if (!icon) {
                return;
            }
            if (task.running === 0 && icon.classList.contains('fa-sync')) {
                icon.classList.remove('fa-sync', 'svg-fa-spin-task');
                icon.classList.add('fa-spinner', 'svg-fa-task');
            } else if (task.running === 1 && icon.classList.contains('fa-spinner')) {
                icon.classList.remove('fa-spinner', 'svg-fa-task');
                icon.classList.add('fa-sync', 'svg-fa-spin-task');
            }
        });
    });
});
