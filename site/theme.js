// Dark for everyone by default, whatever the system preference. A [data-theme-toggle] button
// switches to light by setting data-theme="light" on <html>, and the choice is remembered in
// this browser. Loaded in <head> without defer, so the stored theme applies before first paint.
(() => {
  const KEY = 'theme';
  const root = document.documentElement;
  const read = () => {
    try { return localStorage.getItem(KEY); } catch { return null; }
  };
  const write = (value) => {
    try { localStorage.setItem(KEY, value); } catch { /* storage blocked: the switch still works */ }
  };
  const apply = (theme) => {
    if (theme === 'light') root.dataset.theme = 'light';
    else delete root.dataset.theme;
  };
  const label = (button) => {
    const next = root.dataset.theme === 'light' ? 'dark' : 'light';
    button.textContent = next === 'light' ? 'Light' : 'Dark';
    button.setAttribute('aria-label', `Switch to the ${next} theme`);
  };
  apply(read());
  addEventListener('DOMContentLoaded', () => {
    const buttons = document.querySelectorAll('[data-theme-toggle]');
    for (const button of buttons) {
      label(button);
      button.addEventListener('click', () => {
        const next = root.dataset.theme === 'light' ? 'dark' : 'light';
        apply(next);
        write(next);
        buttons.forEach(label);
      });
    }
  });
})();
