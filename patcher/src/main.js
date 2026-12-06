import { invoke } from '@tauri-apps/api/core';
import { open } from '@tauri-apps/plugin-dialog';

import { applyTranslations, t } from './i18n.js';
import { initModals, showStatus, showError, showManual } from './modals.js';

function normalizeSlashTrim(p) {
  return p.trim().replace(/[\\/]+$/, '');
}

function shortenPath(fullPath, maxLen = 42) {
  if (!fullPath || fullPath.length <= maxLen) return fullPath;
  const head = fullPath.slice(0, 14);
  const tail = fullPath.slice(-(maxLen - 15));
  return `${head}…${tail}`;
}

document.addEventListener('DOMContentLoaded', async () => {
  initModals();
  applyTranslations();

  document.getElementById('btn-help').addEventListener('click', showManual);

  const selectorGroup = document.getElementById('selector-group');
  const selectorLabel = document.getElementById('selector-label');
  const selectWrapper = document.getElementById('select-wrapper');
  const installSelect = document.getElementById('install-select');
  const detectedBadge = document.getElementById('detected-badge');

  const pathInput = document.getElementById('path-input');
  const fieldRow = pathInput.closest('.field-row');
  const actionButtons = document.getElementById('action-buttons');
  const btnInstall = document.getElementById('btn-install');
  const btnReinstall = document.getElementById('btn-reinstall');
  const btnRemove = document.getElementById('btn-remove');

  let detectedInstallations = [];
  let activeDetectedIndex = -1;
  let syncSeq = 0;

  // Scroll to end of path on focus and blur
  pathInput.addEventListener('focus', () => {
    setTimeout(() => {
      pathInput.select();
      pathInput.scrollLeft = pathInput.scrollWidth;
    }, 0);
  });

  pathInput.addEventListener('blur', () => {
    pathInput.scrollLeft = pathInput.scrollWidth;
  });

  function setPathInputValue(val) {
    pathInput.value = val;
    pathInput.scrollLeft = pathInput.scrollWidth;
    pathInput.setSelectionRange(val.length, val.length);
  }

  async function findMatchingDetectedIndex(rawPath) {
    const trimmed = (rawPath || '').trim();
    if (!trimmed || detectedInstallations.length === 0) {
      return -1;
    }

    const norm = normalizeSlashTrim(trimmed);
    const directIdx = detectedInstallations.findIndex(
      (inst) =>
        normalizeSlashTrim(inst.path) === norm ||
        normalizeSlashTrim(inst.canonical_path || '') === norm
    );
    if (directIdx !== -1) {
      return directIdx;
    }

    try {
      const resolvedCanonical = await invoke('resolve_path', { path: trimmed });
      if (!resolvedCanonical) return -1;
      const normResolved = normalizeSlashTrim(resolvedCanonical);
      return detectedInstallations.findIndex(
        (inst) =>
          normalizeSlashTrim(inst.canonical_path || inst.path) === normResolved
      );
    } catch {
      return -1;
    }
  }

  function renderSelectorState(matchedIndex, rawPath) {
    activeDetectedIndex = matchedIndex;
    const hasValue = Boolean((rawPath || '').trim());

    if (matchedIndex !== -1 && detectedInstallations[matchedIndex]) {
      detectedBadge.textContent = `● ${detectedInstallations[matchedIndex].store}`;
      detectedBadge.style.display = 'inline-block';
    } else {
      detectedBadge.style.display = 'none';
    }

    if (detectedInstallations.length <= 1) {
      selectorGroup.style.display = 'none';
      return;
    }

    selectorGroup.style.display = 'block';
    selectorLabel.textContent = `${t('patcher.detected_installations')} (${detectedInstallations.length})`;
    selectWrapper.classList.toggle('is-detected', matchedIndex !== -1);

    installSelect.innerHTML = '';

    if (matchedIndex === -1) {
      const customOpt = document.createElement('option');
      if (hasValue) {
        customOpt.value = '__custom__';
        customOpt.textContent = `✎ ${t('patcher.custom_folder_option')}`;
      } else {
        customOpt.value = '__empty__';
        customOpt.textContent = t('patcher.select_placeholder');
      }
      customOpt.selected = true;
      customOpt.disabled = true;
      installSelect.appendChild(customOpt);
    }

    detectedInstallations.forEach((inst, idx) => {
      const opt = document.createElement('option');
      opt.value = String(idx);
      const shortPath = shortenPath(inst.path);
      if (idx === matchedIndex) {
        opt.textContent = `● ${inst.store} (${t('patcher.detected_tag')}) — ${shortPath}`;
        opt.selected = true;
      } else {
        opt.textContent = `○ ${inst.store} — ${shortPath}`;
      }
      installSelect.appendChild(opt);
    });

    const browseOpt = document.createElement('option');
    browseOpt.value = '__browse__';
    browseOpt.textContent = `📁 ${t('patcher.browse_other_option')}`;
    installSelect.appendChild(browseOpt);
  }

  async function updateStatusButtons(path) {
    actionButtons.style.display = 'flex';
    const trimmed = (path || '').trim();
    if (!trimmed) {
      fieldRow.classList.remove('error');
      btnInstall.textContent = t('patcher.not_found');
      btnInstall.disabled = true;
      btnInstall.style.opacity = '0.5';
      btnInstall.style.cursor = 'not-allowed';
      btnInstall.style.display = 'block';
      btnReinstall.style.display = 'none';
      btnRemove.style.display = 'none';
      return;
    }
    try {
      const isInstalled = await invoke('check_patch_status', { path: trimmed });
      fieldRow.classList.remove('error');
      btnInstall.disabled = false;
      btnInstall.style.opacity = '1';
      btnInstall.style.cursor = 'pointer';

      if (isInstalled) {
        btnInstall.style.display = 'none';
        btnReinstall.style.display = 'block';
        btnRemove.style.display = 'block';
      } else {
        btnInstall.textContent = t('patcher.install');
        btnInstall.style.display = 'block';
        btnReinstall.style.display = 'none';
        btnRemove.style.display = 'none';
      }
    } catch (e) {
      console.warn('Folder validation failed:', e);
      fieldRow.classList.add('error');
      btnInstall.textContent = t('patcher.not_found');
      btnInstall.disabled = true;
      btnInstall.style.opacity = '0.5';
      btnInstall.style.cursor = 'not-allowed';
      btnInstall.style.display = 'block';
      btnReinstall.style.display = 'none';
      btnRemove.style.display = 'none';
    }
  }

  async function syncPathState(rawPath) {
    const seq = ++syncSeq;
    const [matchedIdx] = await Promise.all([
      findMatchingDetectedIndex(rawPath),
      updateStatusButtons(rawPath),
    ]);
    if (seq !== syncSeq) return;
    renderSelectorState(matchedIdx, rawPath);
  }

  async function openFolderPicker() {
    try {
      const currentPath =
        pathInput.value && pathInput.value !== '...' ? pathInput.value : undefined;
      const selected = await open({
        directory: true,
        defaultPath: currentPath,
      });
      if (selected) {
        setPathInputValue(selected);
        await syncPathState(selected);
      }
    } catch (e) {
      console.error(e);
    }
  }

  installSelect.addEventListener('change', async (e) => {
    const val = e.target.value;
    if (val === '__browse__') {
      // Restore visual state first in case the user cancels the folder dialog
      renderSelectorState(activeDetectedIndex, pathInput.value);
      await openFolderPicker();
      return;
    }
    const idx = Number(val);
    if (!Number.isNaN(idx) && detectedInstallations[idx]) {
      const targetPath = detectedInstallations[idx].path;
      setPathInputValue(targetPath);
      renderSelectorState(idx, targetPath);
      await updateStatusButtons(targetPath);
    }
  });

  pathInput.addEventListener('input', (e) => {
    syncPathState(e.target.value);
  });

  document.getElementById('btn-browse').addEventListener('click', openFolderPicker);

  // Poll for external changes (e.g. from file explorer)
  setInterval(() => {
    if (pathInput.value) {
      updateStatusButtons(pathInput.value);
    }
  }, 2000);

  // Load initial detected installations from Rust
  pathInput.placeholder = t('patcher.placeholder');
  try {
    const allDetected = await invoke('detect_all_paths');
    detectedInstallations = Array.isArray(allDetected) ? allDetected : [];

    if (detectedInstallations.length > 0) {
      const initialPath = detectedInstallations[0].path;
      setPathInputValue(initialPath);
      renderSelectorState(0, initialPath);
      await updateStatusButtons(initialPath);
    } else {
      renderSelectorState(-1, '');
      await updateStatusButtons('');
    }
  } catch (e) {
    console.warn('No path detected.', e);
    renderSelectorState(-1, '');
    await updateStatusButtons('');
  }

  function isPermissionError(err) {
    return String(err).toLowerCase().includes('permission denied');
  }

  async function performInstall() {
    if (!pathInput.value) return;
    try {
      await invoke('install_patch', { path: pathInput.value.trim() });
      showStatus(t('patcher.install_success'));
      await updateStatusButtons(pathInput.value);
    } catch (e) {
      if (isPermissionError(e)) {
        showError(t('error.permission_denied.title'), t('error.permission_denied.msg'), e);
      } else {
        showError(t('error.install_failed.title'), t('error.install_failed.msg'), e);
      }
    }
  }

  btnInstall.addEventListener('click', performInstall);
  btnReinstall.addEventListener('click', performInstall);

  btnRemove.addEventListener('click', async () => {
    if (!pathInput.value) return;
    try {
      await invoke('remove_patch', { path: pathInput.value.trim() });
      showStatus(t('patcher.remove_success'));
      await updateStatusButtons(pathInput.value);
    } catch (e) {
      if (isPermissionError(e)) {
        showError(t('error.permission_denied.title'), t('error.permission_denied.msg'), e);
      } else {
        showError(t('error.remove_failed.title'), t('error.remove_failed.msg'), e);
      }
    }
  });
});
