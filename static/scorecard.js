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
