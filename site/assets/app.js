(function () {
  const sidebar = document.querySelector('#sidebar');
  const scrim = document.querySelector('.scrim');
  const search = document.querySelector('#doc-search');
  const results = document.querySelector('#search-results');

  function closeMenu() {
    if (!sidebar) return;
    sidebar.classList.remove('open');
    scrim?.classList.remove('visible');
  }

  document.querySelectorAll('[data-open-menu]').forEach((button) => {
    button.addEventListener('click', () => {
      sidebar?.classList.add('open');
      scrim?.classList.add('visible');
    });
  });
  document.querySelectorAll('[data-close-menu]').forEach((button) => button.addEventListener('click', closeMenu));

  function drawResults(query) {
    if (!results || !window.DOCS) return;
    const needle = query.trim().toLowerCase();
    if (!needle) {
      results.innerHTML = '';
      results.classList.remove('visible');
      return;
    }
    const matches = window.DOCS.filter((doc) => {
      const haystack = [doc.title, doc.nav_title, doc.group, doc.text, ...(doc.headings || [])].join(' ').toLowerCase();
      return haystack.includes(needle);
    }).slice(0, 7);
    results.innerHTML = matches.length
      ? matches.map((doc) => `<a class="search-result" href="${doc.href}">${escapeHtml(doc.nav_title)}<small>${escapeHtml(doc.group)} · ${escapeHtml(doc.title)}</small></a>`).join('')
      : '<div class="search-empty">No matching chapters.</div>';
    results.classList.add('visible');
  }

  function escapeHtml(value) {
    return value.replace(/[&<>'"]/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[char]));
  }

  search?.addEventListener('input', (event) => drawResults(event.target.value));
  search?.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      event.target.value = '';
      drawResults('');
      event.target.blur();
    }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === '/' && document.activeElement !== search) {
      event.preventDefault();
      search?.focus();
    }
  });
  document.addEventListener('click', (event) => {
    if (results && !results.contains(event.target) && event.target !== search) results.classList.remove('visible');
  });
})();
