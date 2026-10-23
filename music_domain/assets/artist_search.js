// Keep filtering in the browser so each keystroke needs no API request or rerun.
export function searchKey(value) {
  return value.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}_]/gu, '');
}

export function matchingArtists(artists, query) {
  if (!query.trim()) return [...artists].sort((a, b) => a.name.localeCompare(b.name, 'en'));
  const key = searchKey(query);
  if (!key) return [];
  const rank = artist => Math.min(...[artist.name, ...artist.aliases].map(name => {
    const candidate = searchKey(name);
    if (candidate === key) return 0;
    if (candidate.startsWith(key)) return 1;
    if (name.split(/\s+/u).some(word => searchKey(word).startsWith(key))) return 2;
    return candidate.includes(key) ? 3 : 4;
  }));
  return artists.map(artist => ({artist, rank: rank(artist)}))
    .filter(row => row.rank < 4)
    .sort((a, b) => a.rank - b.rank || a.artist.name.localeCompare(b.artist.name, 'en'))
    .map(row => row.artist);
}

export default function({parentElement, data, setTriggerValue}) {
  const form = parentElement.querySelector('form');
  const input = form.querySelector('input');
  const panel = form.querySelector('.suggestions');
  const status = form.querySelector('.suggestion-status');
  const list = form.querySelector('[role=listbox]');
  input.value = data.query || '';
  let matches = [], active = -1;
  const close = () => {
    panel.hidden = true;
    input.setAttribute('aria-expanded', 'false');
    input.removeAttribute('aria-activedescendant');
    active = -1;
  };
  const choose = artist => {
    input.value = artist.name;
    close();
    setTriggerValue('action', {type: 'select', key: artist.key});
  };
  const activate = index => {
    active = index;
    [...list.children].forEach((row, i) => row.setAttribute('aria-selected', String(i === active)));
    if (active >= 0) {
      input.setAttribute('aria-activedescendant', list.children[active].id);
      list.children[active].scrollIntoView({block: 'nearest'});
    }
  };
  const update = () => {
    matches = matchingArtists(data.artists, input.value);
    active = -1;
    input.removeAttribute('aria-activedescendant');
    list.replaceChildren();
    status.textContent = !input.value.trim()
      ? `검색 가능한 아티스트 ${matches.length}개 명의 · ↑↓ 이동, Enter 선택`
      : matches.length ? `연관 아티스트 ${matches.length}명 · ↑↓ 이동, Enter 선택` : '일치하는 아티스트가 없습니다.';
    for (const [index, artist] of matches.entries()) {
      const row = document.createElement('button');
      row.type = 'button'; row.className = 'suggestion'; row.id = `artist-option-${index}`;
      row.setAttribute('role', 'option'); row.setAttribute('aria-selected', 'false');
      row.tabIndex = -1;
      const icon = document.createElement('span'); icon.className = 'search-icon'; icon.textContent = '⌕'; icon.setAttribute('aria-hidden', 'true');
      const text = document.createElement('span');
      const name = document.createElement('span'); name.className = 'artist-name'; name.textContent = artist.name; text.append(name);
      if (artist.aliases.length) {
        const alias = document.createElement('span'); alias.className = 'artist-alias'; alias.textContent = artist.aliases.join(' · '); text.append(alias);
      }
      row.append(icon, text);
      row.onpointerdown = event => event.preventDefault();
      row.onclick = () => choose(artist);
      list.append(row);
    }
    panel.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  };
  input.oninput = update;
  input.onfocus = update;
  input.onblur = close;
  input.onkeydown = event => {
    // Enter during Korean IME composition must not submit an unfinished name.
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Escape') { event.preventDefault(); close(); }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (panel.hidden) update();
      if (matches.length) activate(active < 0
        ? (event.key === 'ArrowDown' ? 0 : matches.length - 1)
        : (active + (event.key === 'ArrowDown' ? 1 : -1) + matches.length) % matches.length);
    }
    if (event.key === 'Enter' && !panel.hidden && active >= 0) {
      event.preventDefault(); choose(matches[active]);
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    close();
    setTriggerValue('action', {type: 'search', query: input.value.trim()});
  };
  if (!input.value.trim()) update();
}
