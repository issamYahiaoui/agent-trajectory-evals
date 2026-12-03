// Applies the remembered theme before first paint; loaded in <head> without defer. Dark is
// the default for everyone, whatever the system preference. The switch itself (the icon
// button.theme) is wired by ink.js, which stores the choice under the same key.
(() => {
  try {
    if (localStorage.getItem('theme') === 'light') document.documentElement.dataset.theme = 'light';
  } catch {
    // Storage is blocked: the page opens dark.
  }
})();
