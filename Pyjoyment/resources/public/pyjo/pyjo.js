// Not in Mojolicious: the global hljs, as Pyjoyment bundles the builds of the libraries, which the page loads before
// this file, where Mojo makes one file of them with Vite
hljs.highlightAll();

const toggle = document.querySelector('.theme-toggle');
toggle.addEventListener('click', () => {
  const isDark = document.documentElement.dataset.bsTheme !== 'dark';
  const theme = isDark ? 'dark' : 'light';
  document.documentElement.dataset.bsTheme = theme;
  toggle.setAttribute('aria-checked', isDark);

  // The server renders the right theme on the next request (no flash)
  document.cookie = `pyjo_theme=${theme}; path=/; max-age=31536000; samesite=lax`;
});

const filter = document.querySelector('.route-filter');
if (filter !== null) {
  const card = document.querySelector('#routes');
  const rows = [...card.querySelectorAll('[data-route]')].reverse();

  filter.addEventListener('input', () => {
    const words = filter.value.toLowerCase().split(/\s+/).filter(word => word !== '');

    // Children come before their parents here, so parents of matching routes can stay visible
    let lastDepth = 0;
    for (const row of rows) {
      const route = row.dataset.route.toLowerCase();
      const depth = Number(row.dataset.depth);
      const isVisible = depth < lastDepth || words.every(word => route.includes(word));
      if (isVisible) lastDepth = depth;
      row.classList.toggle('d-none', !isVisible);
    }

    card.classList.toggle('filtering', words.length > 0);
  });
}
