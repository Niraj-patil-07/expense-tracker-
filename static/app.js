const root = document.documentElement;
const pages = [...document.querySelectorAll('[data-page]')];
const navItems = [...document.querySelectorAll('[data-tab]')];
const pageLabel = document.querySelector('#page-label');
const themeButton = document.querySelector('#theme-toggle');

// Keep the preferred appearance between visits. Dark is the default experience.
function setTheme(theme) {
  const nextTheme = theme === 'light' ? 'light' : 'dark';
  root.dataset.theme = nextTheme;
  try { localStorage.setItem('rupee-theme', nextTheme); } catch (_) { /* Storage may be disabled. */ }
  const isDark = nextTheme === 'dark';
  const glyph = themeButton?.querySelector('.theme-glyph');
  if (glyph) glyph.textContent = isDark ? '☼' : '☾';
  themeButton?.setAttribute('aria-label', isDark ? 'Switch to light theme' : 'Switch to dark theme');
  themeButton?.setAttribute('title', isDark ? 'Switch to light theme' : 'Switch to dark theme');
  document.querySelector('meta[name="theme-color"]')?.setAttribute('content', isDark ? '#0a0f1d' : '#f4f6fb');
}

try { setTheme(localStorage.getItem('rupee-theme') || 'dark'); }
catch (_) { setTheme('dark'); }
themeButton?.addEventListener('click', () => setTheme(root.dataset.theme === 'dark' ? 'light' : 'dark'));

function showPage(name) {
  const page = pages.find(item => item.dataset.page === name) || pages[0];
  pages.forEach(item => item.classList.toggle('active', item === page));
  navItems.forEach(item => item.classList.toggle('active', item.dataset.tab === page.dataset.page));
  if (pageLabel) pageLabel.textContent = page.dataset.page[0].toUpperCase() + page.dataset.page.slice(1);
  if (location.hash !== `#${page.dataset.page}`) history.replaceState(null, '', `#${page.dataset.page}`);
}

document.addEventListener('click', event => {
  const tab = event.target.closest('[data-tab]');
  if (tab) {
    event.preventDefault();
    showPage(tab.dataset.tab);
  }
  const opener = event.target.closest('[data-open]');
  if (opener) openModal(opener.dataset.open);
  if (event.target.closest('[data-close]') || event.target.classList.contains('modal-backdrop')) closeModals();
});

function openModal(name) {
  const modal = document.getElementById(`${name}-modal`);
  if (!modal) return;
  closeModals();
  modal.classList.add('open');
  modal.setAttribute('aria-hidden', 'false');
  document.body.style.overflow = 'hidden';
  if (name === 'entry') {
    const form = modal.querySelector('form');
    const activePage = document.querySelector('.page.active')?.dataset.page || 'overview';
    const queryView = new URLSearchParams(location.search).get('view') || 'year';
    const returnPage = form?.querySelector('[name="return_page"]');
    const returnView = form?.querySelector('[name="return_view"]');
    if (returnPage) returnPage.value = activePage;
    if (returnView) returnView.value = queryView;
    const dateField = form?.querySelector('[name="date"]');
    const dateJump = document.querySelector('#calendar-date-jump');
    if (activePage === 'calendar' && dateJump?.value && dateField) dateField.value = dateJump.value;
  }
  modal.querySelector('input:not([type=radio]):not([type=checkbox]),select')?.focus({ preventScroll: true });
}

function closeModals() {
  document.querySelectorAll('.modal-backdrop.open').forEach(modal => {
    modal.classList.remove('open');
    modal.setAttribute('aria-hidden', 'true');
  });
  document.body.style.overflow = '';
}

document.addEventListener('keydown', event => {
  if (event.key === 'Escape') closeModals();
});

const startPage = location.hash.slice(1);
showPage(pages.some(page => page.dataset.page === startPage) ? startPage : 'overview');

// The date picker jumps straight to the selected day, from any calendar view.
document.querySelector('#calendar-date-jump')?.addEventListener('change', event => {
  const value = event.target.value;
  if (value) window.location.href = `${location.pathname}?view=day&date=${encodeURIComponent(value)}#calendar`;
});

// Count-up values add a little motion without changing the underlying amounts.
const money = value => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 2,
}).format(value);

document.querySelectorAll('.count-up[data-count]').forEach(element => {
  const target = Number(element.dataset.count);
  if (!Number.isFinite(target)) return;
  const start = performance.now();
  const duration = 850;
  function tick(now) {
    const progress = Math.min((now - start) / duration, 1);
    const eased = 1 - Math.pow(1 - progress, 3);
    element.textContent = money(target * eased);
    if (progress < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
});

// Reveal panels as they enter the viewport; respect reduced-motion preferences.
const revealItems = document.querySelectorAll('.reveal');
if ('IntersectionObserver' in window) {
  const revealObserver = new IntersectionObserver(entries => entries.forEach(entry => {
    if (entry.isIntersecting) {
      entry.target.classList.add('visible');
      revealObserver.unobserve(entry.target);
    }
  }), { threshold: 0.08 });
  revealItems.forEach(element => revealObserver.observe(element));
} else {
  revealItems.forEach(element => element.classList.add('visible'));
}

// Soft, temporary feedback for saved actions.
document.querySelectorAll('.toast').forEach(toast => {
  window.setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transform = 'translateX(12px)';
    window.setTimeout(() => toast.remove(), 250);
  }, 3200);
});
