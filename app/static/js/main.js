// EcoFleet AI Shared Frontend Helpers

function toggleSidebar() {
  const sidebar = document.getElementById('ecoSidebar');
  if (sidebar) {
    sidebar.classList.toggle('open');
  }
}

function showLoader(message = 'Processing optimization...') {
  const loader = document.getElementById('globalLoader');
  const msgEl = document.getElementById('globalLoaderText');
  if (msgEl) msgEl.textContent = message;
  if (loader) loader.classList.add('show');
}

function hideLoader() {
  const loader = document.getElementById('globalLoader');
  if (loader) loader.classList.remove('show');
}

function showToast(message, type = 'success') {
  const container = document.getElementById('toastContainer');
  if (!container) return;
  const bgMap = {
    success: 'text-bg-success',
    danger: 'text-bg-danger',
    warning: 'text-bg-warning',
    info: 'text-bg-primary',
  };
  const cls = bgMap[type] || 'text-bg-dark';
  const el = document.createElement('div');
  el.className = `toast align-items-center ${cls} border-0`;
  el.setAttribute('role', 'alert');
  el.innerHTML = `
    <div class="d-flex">
      <div class="toast-body">${escapeHtml(message)}</div>
      <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
    </div>
  `;
  container.appendChild(el);
  const toast = new bootstrap.Toast(el, { delay: 4500 });
  toast.show();
  el.addEventListener('hidden.bs.toast', () => el.remove());
}

function escapeHtml(str) {
  if (str === null || str === undefined) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

async function apiJson(url, options = {}) {
  const config = {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  };
  const res = await fetch(url, config);
  const contentType = res.headers.get('content-type') || '';
  const data = contentType.includes('application/json') ? await res.json() : {};
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

async function resetDemoDataAction() {
  if (!confirm('Reset vehicles, depot, collection points, and route plans back to the synthetic Bengaluru demonstration dataset?')) {
    return;
  }
  showLoader('Restoring demonstration dataset and generating initial route plan...');
  try {
    await apiJson('/api/demo/reset', { method: 'POST' });
    showToast('Demonstration dataset restored.', 'success');
    setTimeout(() => window.location.reload(), 600);
  } catch (err) {
    showToast(err.message, 'danger');
  } finally {
    hideLoader();
  }
}

function formatMinutesAsClock(offsetMin, shiftStart = '06:00') {
  const parts = (shiftStart || '06:00').split(':');
  const baseMin = (parseInt(parts[0], 10) || 6) * 60 + (parseInt(parts[1], 10) || 0);
  const total = Math.round(baseMin + (Number(offsetMin) || 0));
  const hh = Math.floor(total / 60) % 24;
  const mm = total % 60;
  return `${String(hh).padStart(2, '0')}:${String(mm).padStart(2, '0')}`;
}
