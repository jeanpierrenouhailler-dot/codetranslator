/** Labels of the statuses of a project file (analysis and translation), shared by the project screens. */
export const FILE_STATUS: Record<string, { label: string; tone: 'ok' | 'warn' | 'bad' | 'muted' }> = {
  translatable: { label: 'Traduisible', tone: 'ok' },
  translated: { label: 'Traduit', tone: 'ok' },
  ai_translated: { label: 'Traduit, avec du code d’IA', tone: 'warn' },
  depends_on_blocked: { label: 'Dépend d’un module bloqué', tone: 'warn' },
  incomplete: { label: 'Dépend d’un module bloqué', tone: 'warn' },
  blocked: { label: 'Bloqué', tone: 'bad' },
  invalid: { label: 'Rejeté par la validation', tone: 'bad' },
  unsupported_language: { label: 'Langage non pris en charge', tone: 'warn' },
  unsupported: { label: 'Langage non pris en charge', tone: 'warn' },
  already_target: { label: 'Déjà dans le langage cible', tone: 'muted' },
  copied: { label: 'Copié', tone: 'muted' },
  replaced: { label: 'Configuration remplacée', tone: 'muted' },
  merged: { label: 'En-tête intégré aux modules', tone: 'muted' },
  excluded: { label: 'Exclu', tone: 'muted' },
  generated: { label: 'Généré', tone: 'muted' },
};
