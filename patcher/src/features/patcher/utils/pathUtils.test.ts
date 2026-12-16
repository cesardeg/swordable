import { describe, expect, it } from 'vitest';
import type { DetectedInstallation } from '../types/patcher.types';
import {
  findCanonicalInstallationIndex,
  findDirectInstallationIndex,
  formatPathForDisplay,
  normalizeSlashTrim,
} from './pathUtils';

const SAMPLE_INSTALLATIONS: readonly DetectedInstallation[] = [
  {
    path: '/Users/player/Library/Application Support/Steam/steamapps/common/Sworcery',
    canonical_path: '/Volumes/Games/Steam/steamapps/common/Sworcery',
    store: 'Steam',
  },
  {
    path: 'C:\\Program Files\\Epic Games\\Sworcery\\res',
    canonical_path: 'C:\\Program Files\\Epic Games\\Sworcery\\res',
    store: 'Epic Games',
  },
];

describe('pathUtils', () => {
  it('trims whitespace and trailing slashes on both Unix and Windows paths', () => {
    expect(normalizeSlashTrim('  /opt/games/sworcery///  ')).toBe('/opt/games/sworcery');
    expect(normalizeSlashTrim('C:\\Games\\Sworcery\\\\')).toBe('C:\\Games\\Sworcery');
  });

  it('leaves paths untouched when they already fit within maxChars', () => {
    expect(formatPathForDisplay('D:\\Games\\Sworcery\\res', 45)).toBe('D:\\Games\\Sworcery\\res');
    expect(formatPathForDisplay('/opt/sworcery/res', 45)).toBe('/opt/sworcery/res');
  });

  it('formats Windows drive paths keeping volume, leading folders, ..., and trailing folders', () => {
    const winSteamPath =
      'C:\\Program Files (x86)\\Steam\\steamapps\\common\\Superbrothers Sword & Sworcery EP\\res';
    const formatted = formatPathForDisplay(winSteamPath, 45);

    expect(formatted).toBe('C:\\Program Files (x86)\\Steam\\...\\res');
    expect(formatted.length).toBeLessThanOrEqual(45);
  });

  it('formats macOS root and mounted /Volumes paths preserving volume and boundary folders', () => {
    const macRootPath =
      '/Users/cesardeg/Library/Application Support/Steam/steamapps/common/Superbrothers Sword & Sworcery EP/swordandsworcery_pc.app/Contents/Resources/Game';
    const formattedRoot = formatPathForDisplay(macRootPath, 45);
    expect(formattedRoot).toBe('/Users/cesardeg/.../Contents/Resources/Game');
    expect(formattedRoot.length).toBeLessThanOrEqual(45);

    const macVolumePath =
      '/Volumes/GamesSSD/SteamLibrary/steamapps/common/Superbrothers Sword & Sworcery EP/Contents/Resources';
    const formattedVol = formatPathForDisplay(macVolumePath, 45);
    expect(formattedVol).toBe('/Volumes/GamesSSD/SteamLibrary/.../Resources');
    expect(formattedVol.length).toBeLessThanOrEqual(45);
  });

  it('formats Windows UNC network paths preserving server/share volume and boundary folders', () => {
    const uncPath =
      '\\\\HomeNAS\\GameVault\\SteamLibrary\\steamapps\\common\\Superbrothers Sword & Sworcery EP\\res';
    const formatted = formatPathForDisplay(uncPath, 45);

    expect(formatted).toBe('\\\\HomeNAS\\GameVault\\SteamLibrary\\...\\res');
    expect(formatted.length).toBeLessThanOrEqual(45);
  });

  it('gracefully handles paths with an oversized final folder name within maxChars', () => {
    const hugeFolder =
      'C:\\Games\\Superbrothers_Sword_And_Sworcery_EP_Deluxe_Anniversary_Collector_Edition';
    const formatted = formatPathForDisplay(hugeFolder, 36);

    expect(formatted.startsWith('C:\\')).toBe(true);
    expect(formatted).toContain('...');
    expect(formatted.length).toBeLessThanOrEqual(36);
  });

  it('matches detected installations directly, including case-insensitive Windows paths and mixed slashes', () => {
    expect(
      findDirectInstallationIndex(
        '/Volumes/Games/Steam/steamapps/common/Sworcery/',
        SAMPLE_INSTALLATIONS,
      ),
    ).toBe(0);
    expect(
      findDirectInstallationIndex(
        'c:/program files/epic games/sworcery/res/',
        SAMPLE_INSTALLATIONS,
      ),
    ).toBe(1);
    expect(findDirectInstallationIndex('/unknown/folder', SAMPLE_INSTALLATIONS)).toBe(-1);
    expect(findDirectInstallationIndex('   ', SAMPLE_INSTALLATIONS)).toBe(-1);
  });

  it('matches installations by resolved canonical path', () => {
    expect(
      findCanonicalInstallationIndex(
        '/Volumes/Games/Steam/steamapps/common/Sworcery',
        SAMPLE_INSTALLATIONS,
      ),
    ).toBe(0);
    expect(findCanonicalInstallationIndex('/nonexistent', SAMPLE_INSTALLATIONS)).toBe(-1);
    expect(findCanonicalInstallationIndex('', SAMPLE_INSTALLATIONS)).toBe(-1);
  });
});
