const games = Array.from(document.querySelectorAll('.game-row'));
const add = document.getElementById('add');
const clear = document.getElementById('clear');

function updateAddButton() {
    add.hidden = games.every(game => !game.hidden);
}

games.forEach((game, index) => {
    const hasEntry = Array.from(game.querySelectorAll('input')).some(input => input.defaultValue !== '');
    game.hidden = index >= 3 && !hasEntry;
});
updateAddButton();
clear.hidden = false;

add.addEventListener('click', () => {
    const game = games.find(row => row.hidden);
    if (game) {
        game.hidden = false;
        game.querySelector('input').focus();
    }
    updateAddButton();
});

clear.addEventListener('click', () => {
    for (const input of document.querySelectorAll('.game-row input')) input.value = '';
    games[0].querySelector('input').focus();
});

// On a failed submit, move focus to the error summary so it is announced and seen.
const errorSummary = document.querySelector('.errors');
if (errorSummary) {
    errorSummary.focus();
    errorSummary.scrollIntoView({ block: 'center' });
}

// The rating-change section is expanded by default; remember if the user collapses it.
const ratingChange = document.getElementById('rating-change');
if (ratingChange) {
    let collapsed = null;
    try { collapsed = localStorage.getItem('ratingChangeCollapsed'); } catch (e) {}
    if (!ratingChange.dataset.forceOpen && collapsed === '1') ratingChange.open = false;
    ratingChange.addEventListener('toggle', () => {
        try { localStorage.setItem('ratingChangeCollapsed', ratingChange.open ? '0' : '1'); } catch (e) {}
    });
}
