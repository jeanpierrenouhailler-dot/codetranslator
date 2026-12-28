/** What the "Version" section of the settings says, from GET /api/v1/updates only. */
import type { UpdateCheckResult, UpdateState } from '../types/api';

const MONTHS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'];

/** "2026-12-27" → "27 décembre 2026" (a calendar date, read without any time zone). */
export function frenchDay(isoDay: string | null | undefined): string | null {
  const m = isoDay ? /^(\d{4})-(\d{2})-(\d{2})/.exec(isoDay) : null;
  if (!m) return null;
  const month = MONTHS[Number(m[2]) - 1];
  return month ? `${Number(m[3])} ${month} ${m[1]}` : null;
}

/** An instant, in the local time of this computer: "28 décembre 2026 à 09:05". */
export function frenchMoment(iso: string | null | undefined, timeZone?: string): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  const parts = new Intl.DateTimeFormat('fr-FR', { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone }).formatToParts(d);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? '';
  return `${get('day')} ${get('month')} ${get('year')} à ${get('hour')}:${get('minute')}`;
}

export type Tone = 'success' | 'info' | 'pending' | 'unavailable';

export interface CheckSummary {
  tone: Tone;
  title: string;
  detail: string;
}

export function summarize(check: UpdateCheckResult | null): CheckSummary {
  if (!check) return { tone: 'info', title: 'Jamais vérifié', detail: 'Aucune vérification n’a encore été faite sur cet ordinateur.' };
  switch (check.status) {
    case 'update_available':
      return { tone: 'pending', title: `Nouvelle version disponible : ${check.latest?.version}`, detail: check.message };
    case 'up_to_date':
      return { tone: 'success', title: 'À jour', detail: check.message };
    case 'not_published':
      return { tone: 'info', title: 'Pas encore publié', detail: check.message };
    default:
      return { tone: 'unavailable', title: 'Vérification impossible', detail: check.message };
  }
}

/** The commands the user runs to install a newer package (nothing is ever installed by the application). */
export function installCommands(state: UpdateState): string[] {
  const asset = state.last_check?.status === 'update_available' ? state.last_check.latest?.asset_name : null;
  if (!asset || !/^codetranslator_[0-9A-Za-z.~+-]+_(amd64|all)\.deb$/.test(asset)) return [];
  return ['codetranslator stop', `sudo apt install ./${asset}`];
}
