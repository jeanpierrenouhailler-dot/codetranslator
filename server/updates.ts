/**
 * Update check. The installed version and its release date come from the package (`release.json`, written by
 * scripts/build_deb.py from CHANGELOG.md) or, from the sources, from package.json and CHANGELOG.md. The latest
 * version is read from the public releases of github.com/nouhailler/swinux-Linux, where each desktop application
 * has its own release and a `.deb` named after its version.
 *
 * Only one request is ever made: the list of releases, with a generic User-Agent and nothing about the user or
 * their projects. Nothing is downloaded or installed: the result only says whether a newer package exists.
 */
import fs from 'node:fs';
import path from 'node:path';

export const RELEASES_API = 'https://api.github.com/repos/nouhailler/swinux-Linux/releases?per_page=100';
export const RELEASES_PAGE = 'https://github.com/nouhailler/swinux-Linux/releases';
export const USER_AGENT = 'CodeTranslator-update-check';
/** Automatic checks: at most one a day. */
export const CHECK_INTERVAL_MS = 24 * 60 * 60 * 1000;
const TIMEOUT_MS = 10_000;

export interface InstalledRelease {
  version: string;
  /** YYYY-MM-DD, from the dated heading of CHANGELOG.md; null for a version not yet released. */
  released_on: string | null;
  /** Where these facts come from. */
  source: 'package' | 'sources';
}

export interface AvailableRelease {
  version: string;
  asset_name: string;
  /** When the package was put online (ISO date-time). */
  published_at: string | null;
  release_url: string;
}

export type CheckStatus = 'up_to_date' | 'update_available' | 'not_published' | 'error';

export interface UpdateCheck {
  checked_at: string;
  status: CheckStatus;
  installed_version: string;
  latest: AvailableRelease | null;
  /** Said to the user as is. */
  message: string;
  automatic: boolean;
}

const DEB = /^codetranslator_(\d+(?:\.\d+)*)(?:[-~+][0-9A-Za-z.~+-]*)?_(?:amd64|all)\.deb$/;

/** Version of a CodeTranslator package file, or null for any other file. */
export function debVersion(name: string): string | null {
  return DEB.exec(name)?.[1] ?? null;
}

/** Numeric comparison of dotted versions: negative when a < b. */
export function compareVersions(a: string, b: string): number {
  const pa = a.split('.').map((n) => Number.parseInt(n, 10) || 0);
  const pb = b.split('.').map((n) => Number.parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const diff = (pa[i] ?? 0) - (pb[i] ?? 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

interface GitHubAsset {
  name?: unknown;
  updated_at?: unknown;
  created_at?: unknown;
}
interface GitHubRelease {
  draft?: unknown;
  html_url?: unknown;
  published_at?: unknown;
  assets?: unknown;
}

/** The newest CodeTranslator package among the releases, or null when none is published. */
export function latestFrom(releases: unknown): AvailableRelease | null {
  if (!Array.isArray(releases)) throw new Error('Réponse inattendue de GitHub (liste de publications attendue).');
  let best: AvailableRelease | null = null;
  for (const release of releases as GitHubRelease[]) {
    if (!release || release.draft === true || !Array.isArray(release.assets)) continue;
    for (const asset of release.assets as GitHubAsset[]) {
      const name = typeof asset?.name === 'string' ? asset.name : '';
      const version = debVersion(name);
      if (!version || (best && compareVersions(version, best.version) <= 0)) continue;
      const when = [asset.updated_at, asset.created_at, release.published_at].find((v) => typeof v === 'string');
      best = {
        version,
        asset_name: name,
        published_at: (when as string | undefined) ?? null,
        release_url: typeof release.html_url === 'string' && release.html_url.startsWith('https://github.com/') ? release.html_url : RELEASES_PAGE,
      };
    }
  }
  return best;
}

/** Date of the heading `## <version> — YYYY-MM-DD` of a changelog, or null. */
export function releaseDate(changelog: string, version: string): string | null {
  const escaped = version.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = new RegExp(`^## ${escaped} — (\\d{4}-\\d{2}-\\d{2})\\b`, 'm').exec(changelog);
  return match ? match[1] : null;
}

/** Facts about the running version, never guessed: unknown parts stay null. */
export function installedRelease(appDir: string): InstalledRelease {
  const packaged = path.join(appDir, 'release.json');
  if (fs.existsSync(packaged)) {
    const data = JSON.parse(fs.readFileSync(packaged, 'utf-8')) as { version?: unknown; released_on?: unknown };
    return {
      version: String(data.version ?? 'inconnue'),
      released_on: typeof data.released_on === 'string' ? data.released_on : null,
      source: 'package',
    };
  }
  let version = 'inconnue';
  try {
    version = String((JSON.parse(fs.readFileSync(path.join(appDir, 'package.json'), 'utf-8')) as { version?: unknown }).version ?? version);
  } catch {
    // Neither a package nor the sources: the version stays unknown.
  }
  let released: string | null = null;
  try {
    released = releaseDate(fs.readFileSync(path.join(appDir, 'CHANGELOG.md'), 'utf-8'), version);
  } catch {
    released = null;
  }
  return { version, released_on: released, source: 'sources' };
}

export function isDue(lastCheckedAt: string | null | undefined, now: number): boolean {
  if (!lastCheckedAt) return true;
  const last = Date.parse(lastCheckedAt);
  return Number.isNaN(last) || now - last >= CHECK_INTERVAL_MS || last > now;
}

/** One check. Never throws: an offline machine gives a result with status "error". */
export async function checkForUpdates(
  installed: InstalledRelease,
  options: { url?: string; automatic?: boolean; fetchImpl?: typeof fetch; now?: () => Date } = {}
): Promise<UpdateCheck> {
  const now = options.now ?? (() => new Date());
  const base = { installed_version: installed.version, automatic: options.automatic === true };
  try {
    const reply = await (options.fetchImpl ?? fetch)(options.url ?? RELEASES_API, {
      headers: { Accept: 'application/vnd.github+json', 'User-Agent': USER_AGENT },
      redirect: 'error',
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!reply.ok) throw new Error(`GitHub a répondu ${reply.status}.`);
    const latest = latestFrom(await reply.json());
    const checked_at = now().toISOString();
    if (!latest) {
      return { ...base, checked_at, status: 'not_published', latest: null, message: 'CodeTranslator n’est pas encore publié sur swinux-Linux : aucune version à comparer.' };
    }
    if (installed.version !== 'inconnue' && compareVersions(latest.version, installed.version) > 0) {
      return { ...base, checked_at, status: 'update_available', latest, message: `La version ${latest.version} est disponible.` };
    }
    return { ...base, checked_at, status: 'up_to_date', latest, message: `Vous avez la dernière version publiée (${latest.version}).` };
  } catch (err) {
    const cause = err instanceof Error ? (err as Error & { cause?: { code?: unknown } }).cause?.code : undefined;
    const reason =
      err instanceof Error && err.name === 'TimeoutError'
        ? 'pas de réponse en 10 s'
        : typeof cause === 'string'
          ? `réseau indisponible : ${cause}`
          : err instanceof Error
            ? err.message
            : String(err);
    return { ...base, checked_at: now().toISOString(), status: 'error', latest: null, message: `Vérification impossible (${reason}). Rien n’a changé ; réessayez plus tard.` };
  }
}
