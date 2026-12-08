import type { DetectedInstallation } from '../types/patcher.types';

export function normalizeSlashTrim(rawPath: string): string {
  return rawPath.trim().replace(/[\\/]+$/, '');
}

function normalizeForDirectComparison(rawPath: string): string {
  const trimmed = normalizeSlashTrim(rawPath);
  // Normalize slash direction and drive-letter casing on Windows paths
  if (/^[A-Za-z]:(?:[\\/]|$)/.test(trimmed) || trimmed.startsWith('\\\\')) {
    return trimmed.replace(/\//g, '\\').toLowerCase();
  }
  return trimmed;
}

interface ParsedPathStructure {
  readonly rootDisplay: string;
  readonly leadingSlash: boolean;
  readonly sep: '/' | '\\';
  readonly segments: readonly string[];
}

function parsePathStructure(rawPath: string): ParsedPathStructure {
  // 1. Windows UNC share: \\Server\Share\folder...
  const uncMatch = /^\\\\([^\\/]+)[\\/]([^\\/]+)(?:[\\/](.*))?$/.exec(rawPath);
  if (uncMatch) {
    const server = uncMatch[1] ?? '';
    const share = uncMatch[2] ?? '';
    const rest = uncMatch[3] ?? '';
    return {
      rootDisplay: `\\\\${server}\\${share}`,
      leadingSlash: false,
      sep: '\\',
      segments: rest.split(/[\\/]+/).filter(Boolean),
    };
  }

  // 2. Windows drive volume: C:\folder... or C:/folder...
  const driveMatch = /^([A-Za-z]:)[\\/](.*)$/.exec(rawPath);
  if (driveMatch) {
    const drive = driveMatch[1] ?? '';
    const rest = driveMatch[2] ?? '';
    return {
      rootDisplay: drive,
      leadingSlash: false,
      sep: '\\',
      segments: rest.split(/[\\/]+/).filter(Boolean),
    };
  }

  // 3. macOS external/mounted volume: /Volumes/<VolumeName>/folder...
  const macVolumeMatch = /^\/Volumes\/([^/]+)(?:\/(.*))?$/.exec(rawPath);
  if (macVolumeMatch) {
    const volumeName = macVolumeMatch[1] ?? '';
    const rest = macVolumeMatch[2] ?? '';
    return {
      rootDisplay: `/Volumes/${volumeName}`,
      leadingSlash: false,
      sep: '/',
      segments: rest.split(/\/+/).filter(Boolean),
    };
  }

  // 4. Unix / macOS root volume: /Users/... or /home/...
  if (rawPath.startsWith('/')) {
    return {
      rootDisplay: '',
      leadingSlash: true,
      sep: '/',
      segments: rawPath.slice(1).split(/\/+/).filter(Boolean),
    };
  }

  // 5. Relative path or free-form input
  const sep: '/' | '\\' = rawPath.includes('\\') && !rawPath.includes('/') ? '\\' : '/';
  return {
    rootDisplay: '',
    leadingSlash: false,
    sep,
    segments: rawPath.split(/[\\/]+/).filter(Boolean),
  };
}

function assemblePath(
  parsed: ParsedPathStructure,
  headSegments: readonly string[],
  tailSegments: readonly string[],
  includeEllipsis: boolean,
): string {
  const middle = includeEllipsis ? ['...'] : [];
  const body = [...headSegments, ...middle, ...tailSegments];

  if (parsed.rootDisplay.length > 0) {
    return [parsed.rootDisplay, ...body].join(parsed.sep);
  }
  if (parsed.leadingSlash) {
    return `/${body.join(parsed.sep)}`;
  }
  return body.join(parsed.sep);
}

function truncateMiddleText(text: string, maxChars: number): string {
  if (text.length <= maxChars) {
    return text;
  }
  if (maxChars <= 4) {
    return text.slice(0, Math.max(0, maxChars));
  }
  const available = maxChars - 3;
  const headLen = Math.ceil(available / 2);
  const tailLen = Math.floor(available / 2);
  return `${text.slice(0, headLen)}...${text.slice(text.length - tailLen)}`;
}

/**
 * Formats a filesystem path to fit within `maxChars` by keeping the volume/root
 * plus as many leading and trailing folder names as fit, collapsing middle folders
 * that cannot be rendered into `...`.
 */
export function formatPathForDisplay(fullPath: string, maxChars = 45): string {
  if (!fullPath || fullPath.length <= maxChars) {
    return fullPath;
  }

  const parsed = parsePathStructure(fullPath);
  const { segments } = parsed;
  const count = segments.length;

  // Greedily keep volume + leading folders + '...' + trailing folders when >= 3 segments
  if (count >= 3) {
    const initialCandidate = assemblePath(parsed, segments.slice(0, 1), segments.slice(-1), true);
    if (initialCandidate.length <= maxChars) {
      let best = initialCandidate;
      let headCount = 1;
      let tailCount = 1;
      let preferTail = true;

      while (headCount + tailCount < count) {
        const tryTailFirst = preferTail;
        preferTail = !preferTail;

        const firstTryHead = tryTailFirst ? headCount : headCount + 1;
        const firstTryTail = tryTailFirst ? tailCount + 1 : tailCount;
        const firstCandidate = assemblePath(
          parsed,
          segments.slice(0, firstTryHead),
          segments.slice(-firstTryTail),
          headCount + tailCount + 1 < count,
        );

        if (firstCandidate.length <= maxChars) {
          headCount = firstTryHead;
          tailCount = firstTryTail;
          best = firstCandidate;
          continue;
        }

        const secondTryHead = tryTailFirst ? headCount + 1 : headCount;
        const secondTryTail = tryTailFirst ? tailCount : tailCount + 1;
        const secondCandidate = assemblePath(
          parsed,
          segments.slice(0, secondTryHead),
          segments.slice(-secondTryTail),
          headCount + tailCount + 1 < count,
        );

        if (secondCandidate.length <= maxChars) {
          headCount = secondTryHead;
          tailCount = secondTryTail;
          best = secondCandidate;
          continue;
        }

        break;
      }

      return best;
    }
  }

  // Fallback 1: volume + '...' + last folder (when first+last together exceed maxChars or count === 2)
  const lastSegment = segments[count - 1];
  if (lastSegment !== undefined && count >= 2) {
    if (parsed.rootDisplay.length > 0) {
      const volumeAndLast = assemblePath(parsed, [], [lastSegment], true);
      if (volumeAndLast.length <= maxChars) {
        return volumeAndLast;
      }
    } else if (parsed.leadingSlash) {
      const rootAndLast = `/.../${lastSegment}`;
      if (rootAndLast.length <= maxChars) {
        return rootAndLast;
      }
    }
  }

  // Fallback 2: preserve volume/first folder prefix and middle-truncate oversized final segment
  if (lastSegment !== undefined) {
    const firstSegment = segments[0];
    const basePrefix =
      parsed.rootDisplay.length > 0
        ? count >= 2
          ? `${parsed.rootDisplay}${parsed.sep}...${parsed.sep}`
          : `${parsed.rootDisplay}${parsed.sep}`
        : parsed.leadingSlash
          ? count >= 2 && firstSegment !== undefined && firstSegment.length + 6 < maxChars * 0.45
            ? `/${firstSegment}/.../`
            : '/.../'
          : '';

    const remaining = maxChars - basePrefix.length;
    if (remaining >= 8) {
      return `${basePrefix}${truncateMiddleText(lastSegment, remaining)}`;
    }
  }

  return truncateMiddleText(fullPath, maxChars);
}

/**
 * Alias preserved for backwards compatibility in public exports.
 */
export function shortenPath(fullPath: string, maxLen = 45): string {
  return formatPathForDisplay(fullPath, maxLen);
}

export function findDirectInstallationIndex(
  rawPath: string,
  installations: readonly DetectedInstallation[],
): number {
  const trimmed = rawPath.trim();
  if (!trimmed || installations.length === 0) {
    return -1;
  }

  const normalizedTarget = normalizeForDirectComparison(trimmed);
  return installations.findIndex(
    (inst) =>
      normalizeForDirectComparison(inst.path) === normalizedTarget ||
      normalizeForDirectComparison(inst.canonical_path) === normalizedTarget,
  );
}

export function findCanonicalInstallationIndex(
  canonicalPath: string,
  installations: readonly DetectedInstallation[],
): number {
  const trimmed = canonicalPath.trim();
  if (!trimmed || installations.length === 0) {
    return -1;
  }

  const normalizedCanonical = normalizeForDirectComparison(trimmed);
  return installations.findIndex(
    (inst) =>
      normalizeForDirectComparison(inst.canonical_path || inst.path) === normalizedCanonical,
  );
}
