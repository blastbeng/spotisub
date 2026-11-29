/* Overview page: infinite scroll, client-side filters and view switching. */
'use strict';

var overviewLoading = false;

document.addEventListener('DOMContentLoaded', function () {
    var socket = getSocket();
    if (socket) {
        socket.on('reimport_all_response', function (msg) {
            var icon = document.getElementById('rescan-button');
            if (icon) {
                icon.classList.toggle('svg-fa-spin', msg && Number(msg.status) === 1);
            }
        });
    }

    filterOverview();
    syncLoadingRow();

    window.addEventListener('scroll', function () {
        var nearBottom = (window.innerHeight + window.scrollY) >=
            (document.documentElement.scrollHeight - 400);
        if (nearBottom) {
            updateData(false);
        }
    }, { passive: true });
});

function hiddenValue(id) {
    var el = document.getElementById(id);
    return el ? el.value : '';
}

function textOf(el) {
    return el ? (el.textContent || el.innerText || '').trim() : '';
}

function dataRows() {
    var tbody = document.getElementById('overview_data');
    if (!tbody) {
        return [];
    }
    return Array.prototype.filter.call(tbody.rows, function (row) {
        return row.id !== 'loading-more';
    });
}

function syncLoadingRow() {
    var loading = document.getElementById('loading-more');
    var total = parseInt(hiddenValue('result_size'), 10) || 0;
    if (!loading) {
        return;
    }
    loading.style.display = dataRows().length >= total ? 'none' : '';
}

function updateData(fromFilter) {
    if (overviewLoading) {
        return;
    }

    var tbody = document.getElementById('overview_data');
    var total = parseInt(hiddenValue('result_size'), 10) || 0;
    var limit = parseInt(hiddenValue('limit'), 10) || 25;
    var order = hiddenValue('order');
    var asc = hiddenValue('asc');
    var overviewUrl = hiddenValue('overview_url');
    var pageInput = document.getElementById('page');

    if (!tbody || !pageInput || total === 0 || !overviewUrl) {
        return;
    }

    var rows = dataRows();
    if (rows.length >= total) {
        syncLoadingRow();
        return;
    }

    var currentPage = parseInt(pageInput.value, 10) || 1;
    var nextPage = Math.floor((rows.length + 1) / limit) + 1;
    if (nextPage <= currentPage) {
        nextPage = currentPage + 1;
    }

    var loading = document.getElementById('loading-more');
    var loadingSpan = document.getElementById('loading-overview-span');
    if (loading) {
        loading.style.display = '';
    }
    if (loadingSpan) {
        loadingSpan.textContent = rows.length + '/' + total;
    }

    overviewLoading = true;
    var xhr = new XMLHttpRequest();
    xhr.open('GET', overviewUrl + nextPage + '/' + limit + '/' + order + '/' + asc + '/', true);

    xhr.onreadystatechange = function () {
        if (this.readyState !== 4) {
            return;
        }
        overviewLoading = false;
        if (this.status !== 200) {
            syncLoadingRow();
            return;
        }

        pageInput.value = nextPage;

        var parsed = document.createElement('tbody');
        parsed.innerHTML = this.responseText;

        var added = false;
        Array.prototype.forEach.call(parsed.rows, function (row) {
            if (!row.id || document.getElementById(row.id)) {
                return;
            }
            var node = document.createRange().createContextualFragment(row.outerHTML).firstElementChild;
            if (loading) {
                tbody.insertBefore(node, loading);
            } else {
                tbody.appendChild(node);
            }
            added = true;
        });

        syncLoadingRow();

        if (added && fromFilter) {
            filterOverview();
        } else if (!added) {
            if (loadingSpan) {
                loadingSpan.textContent = 'Loading...';
            }
        }
    };

    xhr.send();
}

function filterOverview() {
    var textEl = document.getElementById('filter-overview-text');
    var typeEl = document.getElementById('filter-type-overview-select');
    var emptyEl = document.getElementById('hide-empty-overview-check');

    var text = (textEl ? textEl.value : '').toUpperCase();
    var type = (typeEl ? typeEl.value : '').toUpperCase();
    var hideEmpty = emptyEl ? emptyEl.checked : true;

    var hidden = false;
    dataRows().forEach(function (row) {
        var name = textOf(row.querySelector('.cell-name')).toUpperCase();
        var rowType = textOf(row.querySelector('.cell-type')).toUpperCase();
        var progress = row.querySelector('progress');

        var hide = false;
        if (text && name.indexOf(text) === -1) {
            hide = true;
        }
        if (type && rowType.indexOf(type) === -1) {
            hide = true;
        }
        if (hideEmpty && progress && Number(progress.value) === 0) {
            hide = true;
        }

        row.style.display = hide ? 'none' : '';
        if (hide) {
            hidden = true;
        }
    });

    if (hidden) {
        updateData(true);
    }
}

function resetFilters() {
    var textEl = document.getElementById('filter-overview-text');
    var typeEl = document.getElementById('filter-type-overview-select');
    var emptyEl = document.getElementById('hide-empty-overview-check');
    if (textEl) {
        textEl.value = '';
    }
    if (typeEl) {
        typeEl.value = '';
    }
    if (emptyEl) {
        emptyEl.checked = true;
    }
    filterOverview();
}

function setView(mode) {
    var table = document.getElementById('data');
    if (!table) {
        return;
    }
    table.classList.toggle('table-card', mode === 'poster');
    table.classList.toggle('table-striped', mode !== 'poster');
    closeAllMenus();
}

function displayTable() {
    setView('table');
}

function displayPoster() {
    setView('poster');
}
