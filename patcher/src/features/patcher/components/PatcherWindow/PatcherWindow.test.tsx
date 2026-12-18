import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { PatcherWindow } from './PatcherWindow';
import { createMockPatcherGateway } from '@/test/mocks/createMockPatcherGateway';
import { renderWithProviders } from '@/test/testUtils';

describe('PatcherWindow & GamePathCombobox integration', () => {
  it('renders contracted path initially without scroll offset, expands & selects all on focus, and re-contracts on blur', async () => {
    const user = userEvent.setup();
    const longSteamPath =
      'C:\\Program Files (x86)\\Steam\\steamapps\\common\\Superbrothers Sword & Sworcery EP\\res';

    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() =>
        Promise.resolve([
          {
            path: longSteamPath,
            canonical_path: longSteamPath,
            store: 'Steam',
          },
        ]),
      ),
      checkPatchStatus: vi.fn(() => Promise.resolve(false)),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const combobox = await screen.findByRole<HTMLInputElement>('combobox');

    // Initial unfocused display: contracted with volume + first/last folders + '...' and scrollLeft === 0
    await waitFor(() => {
      expect(combobox.value).toBe('C:\\Program Files (x86)\\Steam\\...\\res');
    });
    expect(combobox.scrollLeft).toBe(0);
    expect(screen.getByTestId('detected-store-badge')).toHaveTextContent('● Steam');

    // Focus: immediately expands full uncontracted path and selects the entire text for quick deletion
    await user.click(combobox);
    expect(combobox.value).toBe(longSteamPath);
    expect(combobox.selectionStart).toBe(0);
    expect(combobox.selectionEnd).toBe(longSteamPath.length);

    // Blur: returns to contracted display path without scrolling to end
    await user.tab();
    expect(combobox.value).toBe('C:\\Program Files (x86)\\Steam\\...\\res');
    expect(combobox.scrollLeft).toBe(0);
  });

  it('unifies dropdown selection, free-text option matching, and folder picker in a single combobox', async () => {
    const user = userEvent.setup();
    const installations = [
      {
        path: 'C:\\Program Files (x86)\\Steam\\steamapps\\common\\Sworcery\\res',
        canonical_path: 'C:\\Program Files (x86)\\Steam\\steamapps\\common\\Sworcery\\res',
        store: 'Steam',
      },
      {
        path: 'D:\\Epic Games\\Sworcery\\res',
        canonical_path: 'D:\\Epic Games\\Sworcery\\res',
        store: 'Epic Games',
      },
    ];

    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() => Promise.resolve(installations)),
      checkPatchStatus: vi.fn((p: string) => Promise.resolve(p.includes('Epic'))),
      pickDirectory: vi.fn(() => Promise.resolve('E:\\Custom\\DRMFree\\Sworcery\\res')),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const combobox = await screen.findByRole<HTMLInputElement>('combobox');
    await waitFor(() => {
      expect(screen.getByTestId('detected-store-badge')).toHaveTextContent('● Steam');
    });

    // Open dropdown via chevron button and verify Steam is marked selected
    const toggleBtn = screen.getByRole('button', { name: 'Instalaciones detectadas' });
    await user.click(toggleBtn);

    const options = screen.getAllByRole('option');
    expect(options).toHaveLength(2);
    expect(options[0]).toHaveAttribute('aria-selected', 'true');
    expect(options[1]).toHaveAttribute('aria-selected', 'false');

    // Select Epic Games from dropdown
    const epicOption = options[1];
    if (!epicOption) {
      throw new Error('Expected second option to exist');
    }
    await user.click(epicOption);
    expect(combobox.value).toBe('D:\\Epic Games\\Sworcery\\res');
    expect(screen.getByTestId('detected-store-badge')).toHaveTextContent('● Epic Games');
    expect(
      await screen.findByRole('button', { name: 'Reinstalar traducción' }),
    ).toBeInTheDocument();

    // Pick a custom folder via the highlighted Folder Picker button (passes full current path as defaultPath)
    await user.click(screen.getByRole('button', { name: 'Elegir carpeta' }));
    expect(gateway.pickDirectory).toHaveBeenCalledWith('D:\\Epic Games\\Sworcery\\res');
    expect(combobox.value).toBe('E:\\Custom\\DRMFree\\Sworcery\\res');

    // Store badge disappears for custom folder, but fixed-height header container remains in place
    expect(screen.queryByTestId('detected-store-badge')).not.toBeInTheDocument();
    expect(screen.getByTestId('combobox-field-header')).toBeInTheDocument();

    // Typing a path that matches Steam automatically marks Steam as selected again!
    await user.click(combobox);
    await user.clear(combobox);
    await user.type(combobox, 'c:/program files (x86)/steam/steamapps/common/sworcery/res');

    await waitFor(() => {
      expect(screen.getByTestId('detected-store-badge')).toHaveTextContent('● Steam');
    });

    await user.click(toggleBtn);
    const updatedOptions = screen.getAllByRole('option');
    expect(updatedOptions[0]).toHaveAttribute('aria-selected', 'true');
  });

  it('supports keyboard navigation (ArrowDown, Enter, Escape) in the combobox dropdown', async () => {
    const user = userEvent.setup();
    const installations = [
      { path: '/Steam/Sworcery/res', canonical_path: '/Steam/Sworcery/res', store: 'Steam' },
      { path: '/GOG/Sworcery/res', canonical_path: '/GOG/Sworcery/res', store: 'GOG' },
    ];

    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() => Promise.resolve(installations)),
      checkPatchStatus: vi.fn(() => Promise.resolve(false)),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const combobox = await screen.findByRole<HTMLInputElement>('combobox');
    await waitFor(() => {
      expect(combobox.value).toBe('/Steam/Sworcery/res');
    });

    await user.click(combobox);
    // First ArrowDown opens listbox at active index (0); second ArrowDown highlights index 1 (GOG)
    await user.keyboard('{ArrowDown}{ArrowDown}{Enter}');

    expect(combobox.value).toBe('/GOG/Sworcery/res');
    expect(screen.getByTestId('detected-store-badge')).toHaveTextContent('● GOG');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('completes patch installation and transitions action buttons cleanly', async () => {
    const user = userEvent.setup();
    let isInstalled = false;

    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() =>
        Promise.resolve([
          {
            path: '/Games/Steam/Sworcery/res',
            canonical_path: '/Games/Steam/Sworcery/res',
            store: 'Steam',
          },
        ]),
      ),
      checkPatchStatus: vi.fn(() => Promise.resolve(isInstalled)),
      installPatch: vi.fn(() => {
        isInstalled = true;
        return Promise.resolve();
      }),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const installBtn = await screen.findByRole('button', { name: 'Instalar traducción' });
    await user.click(installBtn);

    expect(gateway.installPatch).toHaveBeenCalledWith('/Games/Steam/Sworcery/res');

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(
        /¡Listo! Traducción instalada\.\s*Abre o reinicia el juego para que surta efecto\./,
      ),
    ).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    expect(screen.getByRole('button', { name: 'Reinstalar traducción' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Quitar traducción' })).toBeInTheDocument();
  });

  it('marks invalid manual paths with error styling and disables installation', async () => {
    const user = userEvent.setup();
    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() => Promise.resolve([])),
      checkPatchStatus: vi.fn(() =>
        Promise.reject(new Error('sworcery.dat not found in target folder')),
      ),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'pt' });

    const notFoundBtn = await screen.findByRole('button', { name: 'Jogo não encontrado' });
    expect(notFoundBtn).toBeDisabled();

    const combobox = screen.getByPlaceholderText('Selecione a pasta do jogo...');
    await user.type(combobox, '/invalid/folder');

    await waitFor(() => {
      expect(combobox).toHaveAttribute('aria-invalid', 'true');
    });
    expect(screen.getByRole('button', { name: 'Jogo não encontrado' })).toBeDisabled();
  });

  it('displays localized permission denied ErrorModal when patching a protected folder fails', async () => {
    const user = userEvent.setup();
    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() =>
        Promise.resolve([
          {
            path: '/Applications/Sworcery.app/Contents/Resources',
            canonical_path: '/Applications/Sworcery.app/Contents/Resources',
            store: 'Mac App Store',
          },
        ]),
      ),
      checkPatchStatus: vi.fn(() => Promise.resolve(false)),
      installPatch: vi.fn(() =>
        Promise.reject(
          new Error(
            'Permission denied writing to /Applications/Sworcery.app/Contents/Resources/sworcery.dat',
          ),
        ),
      ),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const installBtn = await screen.findByRole('button', { name: 'Instalar traducción' });
    await user.click(installBtn);

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText('Sin permisos en esta carpeta')).toBeInTheDocument();
    expect(within(dialog).getByTestId('error-detail')).toHaveTextContent('Permission denied');
  });

  it('renders multiline remove failure error message without raw <br> tags and handles patch removal', async () => {
    const user = userEvent.setup();
    const removeMock = vi
      .fn<(path: string) => Promise<void>>()
      .mockRejectedValueOnce(new Error('No backup files found — translation may not be installed.'))
      .mockResolvedValueOnce(undefined);

    let isInstalled = true;
    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() =>
        Promise.resolve([
          {
            path: '/Games/Sworcery/res',
            canonical_path: '/Games/Sworcery/res',
            store: 'Steam',
          },
        ]),
      ),
      checkPatchStatus: vi.fn(() => Promise.resolve(isInstalled)),
      removePatch: vi.fn(async (p: string) => {
        await removeMock(p);
        isInstalled = false;
      }),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const removeBtn = await screen.findByRole('button', { name: 'Quitar traducción' });

    await user.click(removeBtn);
    const errorDialog = await screen.findByRole('dialog');
    expect(within(errorDialog).getByText('No se pudo restaurar')).toBeInTheDocument();
    expect(errorDialog.textContent).not.toContain('<br>');
    expect(errorDialog.querySelector('br')).not.toBeNull();

    await user.click(within(errorDialog).getByRole('button', { name: 'Aceptar' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Quitar traducción' }));
    const statusDialog = await screen.findByRole('dialog');
    expect(
      within(statusDialog).getByText(
        /¡Listo! Idioma original restaurado\.\s*Abre o reinicia el juego para que surta efecto\./,
      ),
    ).toBeInTheDocument();

    await user.click(within(statusDialog).getByRole('button', { name: 'Aceptar' }));
    expect(screen.getByRole('button', { name: 'Instalar traducción' })).toBeInTheDocument();
  });

  it('opens and closes the 6-step ManualModal via help button and backdrop click', async () => {
    const user = userEvent.setup();
    const gateway = createMockPatcherGateway();

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    await user.click(screen.getByRole('button', { name: 'Ayuda' }));

    const manualDialog = await screen.findByRole('dialog');
    expect(within(manualDialog).getByText('¿Cómo funciona?')).toBeInTheDocument();
    expect(within(manualDialog).getByText('01')).toBeInTheDocument();
    expect(within(manualDialog).getByText('06')).toBeInTheDocument();

    await user.click(screen.getByTestId('modal-overlay-manual'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('polls external patch status changes on disk at the configured interval', async () => {
    vi.useFakeTimers();
    try {
      let externalInstalled = false;
      const gateway = createMockPatcherGateway({
        detectAllInstallations: vi.fn(() =>
          Promise.resolve([
            {
              path: '/Games/Sworcery/res',
              canonical_path: '/Games/Sworcery/res',
              store: 'Steam',
            },
          ]),
        ),
        checkPatchStatus: vi.fn(() => Promise.resolve(externalInstalled)),
      });

      renderWithProviders(<PatcherWindow pollIntervalMs={1000} />, { gateway, locale: 'es' });

      await act(async () => {
        await Promise.resolve();
      });

      expect(screen.getByRole('button', { name: 'Instalar traducción' })).toBeInTheDocument();

      externalInstalled = true;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1100);
      });

      expect(screen.getByRole('button', { name: 'Reinstalar traducción' })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('presents a cross-locale installation (Spanish active on disk, Portuguese patcher opened) as a fresh Portuguese install', async () => {
    const user = userEvent.setup();
    let activeDiskLocale: 'es' | 'pt' = 'es';

    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() =>
        Promise.resolve([
          {
            path: '/Games/Steam/Sworcery/res',
            canonical_path: '/Games/Steam/Sworcery/res',
            store: 'Steam',
          },
        ]),
      ),
      checkPatchStatus: vi.fn(() => Promise.resolve(activeDiskLocale === 'pt')),
      installPatch: vi.fn(() => {
        activeDiskLocale = 'pt';
        return Promise.resolve();
      }),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'pt' });

    // Cross-locale (`es` on disk, `pt` patcher): shows "Instalar tradução" as a brand-new install
    const installPtBtn = await screen.findByRole('button', { name: 'Instalar tradução' });
    expect(screen.queryByRole('button', { name: 'Reinstalar tradução' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remover tradução' })).not.toBeInTheDocument();

    await user.click(installPtBtn);
    expect(gateway.installPatch).toHaveBeenCalledWith('/Games/Steam/Sworcery/res');

    const dialog = await screen.findByRole('dialog');
    expect(
      within(dialog).getByText(
        /Pronto! Tradução instalada\.\s*Abra ou reinicie o jogo para aplicar as alterações\./,
      ),
    ).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(screen.getByRole('button', { name: 'Reinstalar tradução' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remover tradução' })).toBeInTheDocument();
  });

  it('debounces manual path typing to avoid per-keystroke disk IPC calls', async () => {
    const user = userEvent.setup();
    const checkPatchStatus = vi.fn(() => Promise.resolve(false));
    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() => Promise.resolve([])),
      checkPatchStatus,
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });
    const combobox = await screen.findByPlaceholderText('Selecciona la carpeta del juego...');

    await user.type(combobox, '/Games/Sworcery/res');

    await waitFor(() => {
      expect(checkPatchStatus).toHaveBeenCalledWith('/Games/Sworcery/res');
    });
    // Rather than 19 IPC calls (one per keystroke), debouncing coalesces rapid typing
    expect(checkPatchStatus.mock.calls.length).toBeLessThanOrEqual(2);
  });

  it('traps Tab focus inside open modals, exposes localized close aria-label/title, and restores trigger focus on close', async () => {
    const user = userEvent.setup();
    const gateway = createMockPatcherGateway();

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const helpBtn = await screen.findByRole('button', { name: 'Ayuda' });
    await user.click(helpBtn);

    const dialog = await screen.findByRole('dialog');
    const closeDotBtn = within(dialog).getByRole('button', { name: 'Cerrar' });
    const understoodBtn = within(dialog).getByRole('button', { name: 'Entendido' });

    expect(closeDotBtn).toHaveAttribute('title', 'Cerrar');
    // Initial focus lands on the modal's primary footer action button
    expect(understoodBtn).toHaveFocus();

    // Tab wraps back to the modal's first focusable control (never escaping to background buttons)
    await user.tab();
    expect(closeDotBtn).toHaveFocus();

    // Shift+Tab wraps backwards to the last focusable control inside the modal
    await user.tab({ shift: true });
    expect(understoodBtn).toHaveFocus();

    // Closing restores keyboard focus back to the Help trigger button
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(helpBtn).toHaveFocus();
  });

  it('shows versioned update CTA when a newer patch version is available and transitions to reinstall after updating', async () => {
    const user = userEvent.setup();
    let installedVersion = '1.0.0';

    const gateway = createMockPatcherGateway({
      detectAllInstallations: vi.fn(() =>
        Promise.resolve([
          {
            path: '/Games/Steam/Sworcery/res',
            canonical_path: '/Games/Steam/Sworcery/res',
            store: 'Steam',
          },
        ]),
      ),
      checkPatchStatus: vi.fn(() =>
        Promise.resolve({
          installed: true,
          installed_locale: 'es',
          target_locale: 'es',
          installed_version: installedVersion,
          target_version: '1.1.0',
          update_available: installedVersion !== '1.1.0',
          has_any_patch: true,
          has_backup: true,
        }),
      ),
      installPatch: vi.fn(() => {
        installedVersion = '1.1.0';
        return Promise.resolve();
      }),
    });

    renderWithProviders(<PatcherWindow pollIntervalMs={0} />, { gateway, locale: 'es' });

    const updateBtn = await screen.findByRole('button', { name: 'Actualizar a v1.1.0' });
    expect(screen.getByText('Traducción · Español · v1.1.0')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Quitar traducción' })).toBeInTheDocument();

    await user.click(updateBtn);
    await user.keyboard('{Escape}');

    expect(screen.getByRole('button', { name: 'Reinstalar traducción' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Actualizar a v1.1.0' })).not.toBeInTheDocument();
  });
});
