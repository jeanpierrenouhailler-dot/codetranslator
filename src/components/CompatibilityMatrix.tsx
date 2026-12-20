import type { CompatibilityEntry, ConstructStatus } from '../types/api';

const TONE: Record<ConstructStatus, string> = {
  SUPPORTED: 'text-emerald-700 dark:text-emerald-400',
  PARTIAL: 'text-amber-700 dark:text-amber-400',
  UNSUPPORTED: 'text-red-700 dark:text-red-400',
  NOT_VERIFIED: 'text-slate-500 dark:text-slate-400',
};
const LABEL: Record<ConstructStatus, string> = {
  SUPPORTED: 'Pris en charge',
  PARTIAL: 'Partiel',
  UNSUPPORTED: 'Non pris en charge',
  NOT_VERIFIED: 'Non vérifié',
};

/** What the conformance suite established, construction by construction, in both directions. */
export function CompatibilityMatrix({ entries }: { entries: CompatibilityEntry[] }) {
  const verified = entries.filter((e) => e.verification);
  if (verified.length === 0) return null;
  const constructs = verified[0].verification!.constructs.map((c) => c.id);
  const statuses = verified[0].verification!.statuses;
  return (
    <div className="space-y-3">
      {verified.map(({ source, target, verification: v }) => (
        <p key={`${source}-${target}`} className="text-xs text-slate-600 dark:text-slate-400">
          <span className="font-mono text-slate-900 dark:text-slate-100">{source} → {target}</span> : {v!.label}
          {v!.results_current
            ? ` — ${v!.cases.passed}/${v!.cases.total} cas conformes à l’attendu, suite exécutée le ${new Date(v!.recorded_at!).toLocaleString('fr-FR')}.`
            : ` — ${v!.reason}`}
        </p>
      ))}
      <div className="overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead>
            <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 dark:text-slate-400">
              <th className="py-2 pr-3 font-medium">Construction</th>
              {verified.map((e) => (
                <th key={`${e.source}-${e.target}`} className="py-2 pr-3 font-medium font-mono">{e.source} → {e.target}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
            {constructs.map((id) => (
              <tr key={id}>
                <td className="py-2 pr-3 text-slate-700 dark:text-slate-300">
                  {verified[0].verification!.constructs.find((c) => c.id === id)!.label}
                </td>
                {verified.map((e) => {
                  const c = e.verification!.constructs.find((x) => x.id === id)!;
                  const detail = [
                    `${c.cases} cas`,
                    c.same ? `${c.same} identiques` : '',
                    c.warned.length ? `avertissements : ${c.warned.join(', ')}` : '',
                    c.blocked.length ? `${c.blocked.length} refusés` : '',
                  ].filter(Boolean).join(' · ');
                  return (
                    <td key={`${e.source}-${e.target}`} className="py-2 pr-3" title={detail}>
                      <span className={`font-medium ${TONE[c.status]}`}>{LABEL[c.status]}</span>
                      <span className="block text-[11px] text-slate-500 dark:text-slate-400">{detail}</span>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="space-y-0.5 text-[11px] text-slate-500 dark:text-slate-400">
        {(Object.keys(LABEL) as ConstructStatus[]).map((s) => (
          <li key={s}><span className={`font-medium ${TONE[s]}`}>{LABEL[s]}</span> — {statuses[s].split(' : ')[1] ?? statuses[s]}</li>
        ))}
        <li>{verified[0].verification!.scope} Des tests réussis ne prouvent pas l’équivalence sur toutes les entrées.</li>
      </ul>
    </div>
  );
}
