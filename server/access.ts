/**
 * Who may talk to the local server.
 *
 * By default it listens on 127.0.0.1 only. A request is then trusted because of where it comes from,
 * so two web attacks must be refused explicitly: another site posting to this address (Origin) and a
 * hostile domain name resolving to it (Host, "DNS rebinding"). CORS is not an access control and is
 * not used as one: no CORS header is ever sent.
 *
 * Listening on a wider address is an explicit choice (CODETRANSLATOR_HOST). Every request that does not
 * come from this computer must then present the access token.
 */
import crypto from 'node:crypto';
import type { NextFunction, Request, Response } from 'express';

const LOCAL_NAMES = new Set(['localhost', '127.0.0.1', '[::1]']);
const COOKIE = 'codetranslator_access';
const TOKEN = /^[A-Za-z0-9._~-]{24,200}$/;

export interface AccessConfig {
  host: string;
  /** null when the server is reachable from this computer only. */
  token: string | null;
}

export function readAccessConfig(env: NodeJS.ProcessEnv): AccessConfig {
  const host = (env.CODETRANSLATOR_HOST ?? '').trim() || '127.0.0.1';
  if (host === 'localhost' || host === '::1' || /^127(\.\d{1,3}){3}$/.test(host)) return { host, token: null };
  const chosen = env.CODETRANSLATOR_ACCESS_TOKEN ?? '';
  if (chosen && !TOKEN.test(chosen)) {
    throw new Error('CODETRANSLATOR_ACCESS_TOKEN : 24 à 200 lettres non accentuées, chiffres ou « . _ ~ - ».');
  }
  return { host, token: chosen || crypto.randomBytes(24).toString('base64url') };
}

/** True for a request made by this computer, under a local name, without an intermediary. */
export function isLocalRequest(req: Request): boolean {
  const address = (req.socket.remoteAddress ?? '').replace(/^::ffff:/, '');
  const local = address === '::1' || address.startsWith('127.');
  return local && LOCAL_NAMES.has(hostName(req.headers.host)) && !req.headers['x-forwarded-for'] && !req.headers.forwarded;
}

function hostName(host: string | undefined): string {
  return (host ?? '').toLowerCase().replace(/:\d+$/, '');
}

function sameOrigin(req: Request): boolean {
  const origin = req.headers.origin;
  if (origin === undefined) return true; // not a browser, or a same-origin read
  try {
    return new URL(origin).host === (req.headers.host ?? '').toLowerCase();
  } catch {
    return false; // "null" and malformed values
  }
}

function matches(token: string, candidate: unknown): boolean {
  if (typeof candidate !== 'string') return false;
  const digest = (value: string) => crypto.createHash('sha256').update(value).digest();
  return crypto.timingSafeEqual(digest(token), digest(candidate));
}

function presented(req: Request): string | undefined {
  const header = req.headers.authorization;
  if (header?.startsWith('Bearer ')) return header.slice(7);
  const cookie = (req.headers.cookie ?? '').split(';').map((part) => part.trim()).find((part) => part.startsWith(`${COOKIE}=`));
  return cookie?.slice(COOKIE.length + 1);
}

/** First middleware of the application: protects the pages as well as the API. */
export function accessGuard(token: string | null) {
  return (req: Request, res: Response, next: NextFunction): void => {
    const refuse = (status: number, code: string, error: string) => {
      res.status(status).json({ error, code });
    };
    if (!sameOrigin(req)) {
      refuse(403, 'ORIGIN_REFUSED', 'Requête refusée : elle vient d’un autre site.');
      return;
    }
    if (isLocalRequest(req)) {
      next();
      return;
    }
    if (token === null) {
      refuse(403, 'HOST_REFUSED', 'Requête refusée : ce serveur ne répond qu’à l’ordinateur qui l’exécute.');
      return;
    }
    if (matches(token, presented(req))) {
      next();
      return;
    }
    if (req.method === 'GET' && req.path === '/' && matches(token, req.query.token)) {
      // The link printed in the terminal: keep the token in a cookie and drop it from the address.
      res.cookie(COOKIE, token, { httpOnly: true, sameSite: 'strict', path: '/' });
      res.redirect(303, '/');
      return;
    }
    refuse(401, 'ACCESS_TOKEN_REQUIRED', 'Accès distant : ouvrez le lien affiché dans le terminal de CodeTranslator.');
  };
}

const PAGE_PATHS = /^\/(?:$|index\.html$|src\/|node_modules\/|@)/;

/**
 * Development mode serves source files. Vite would also serve the rest of the repository: the database,
 * the imported projects, and their HTML files as if they were pages of the application.
 */
export function developmentFiles(req: Request, res: Response, next: NextFunction): void {
  let decoded = '';
  try {
    decoded = decodeURIComponent(req.path);
  } catch {
    // refused below
  }
  if (!PAGE_PATHS.test(decoded) || /(^|[\\/])\.\.([\\/]|$)/.test(decoded) || decoded.includes('\0')) {
    res.status(404).type('text/plain').send('Introuvable.');
    return;
  }
  next();
}
