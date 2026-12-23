(() => {
  const toggle = document.querySelector('.theme-toggle');
  const preference = window.matchMedia('(prefers-color-scheme: dark)');
  const storageKey = 'wudyhub-theme-mode';
  let mode = (() => {
    try {
      const value = localStorage.getItem(storageKey);
      return value === 'dark' || value === 'light' ? value : 'system';
    } catch { return 'system'; }
  })();

  function applyTheme() {
    const deviceTheme = preference.matches ? 'dark' : 'light';
    const activeTheme = mode === 'system' ? deviceTheme : mode;
    const nextTheme = mode === 'system' ? (deviceTheme === 'dark' ? 'light' : 'dark') : (mode === deviceTheme ? 'system' : deviceTheme);
    document.documentElement.dataset.theme = activeTheme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', activeTheme === 'dark' ? '#171916' : '#f7f5f0');
    if (!toggle) return;
    toggle.querySelector('span').textContent = nextTheme === 'dark' ? '☾' : nextTheme === 'light' ? '☀' : '◐';
    const nextLabel = nextTheme === 'system' ? 'use your device theme' : `switch to ${nextTheme} theme`;
    toggle.setAttribute('aria-label', `Current theme: ${mode === 'system' ? `device (${deviceTheme})` : mode}. Click to ${nextLabel}.`);
    toggle.title = `Theme: ${mode === 'system' ? `device (${deviceTheme})` : mode} · Click to ${nextLabel}`;
  }

  toggle?.addEventListener('click', () => {
    const deviceTheme = preference.matches ? 'dark' : 'light';
    if (mode === 'system') mode = deviceTheme === 'dark' ? 'light' : 'dark';
    else if (mode !== deviceTheme) mode = deviceTheme;
    else mode = 'system';
    try {
      if (mode === 'system') localStorage.removeItem(storageKey);
      else localStorage.setItem(storageKey, mode);
    } catch { /* The selected theme still applies until this page closes. */ }
    applyTheme();
  });
  preference.addEventListener?.('change', () => { if (mode === 'system') applyTheme(); });
  applyTheme();
})();
