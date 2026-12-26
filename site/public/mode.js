try {
  const saved = localStorage.getItem('odere-pro-mode');
  if (saved === 'dark' || saved === 'light') document.documentElement.dataset.mode = saved;
} catch {
  document.documentElement.removeAttribute('data-mode');
}
