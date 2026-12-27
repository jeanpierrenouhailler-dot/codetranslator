import { useCallback, useEffect, useState } from 'react';
import { Trash2 } from 'lucide-react';
import { ImportPanel } from '../components/ImportPanel';
import { EmptyState, ErrorState, LoadingState } from '../components/StatusView';
import { deleteProject, fetchProjects } from '../lib/api';
import type { ProjectRecord } from '../types/api';
import { ProjectWorkspace } from './ProjectWorkspace';

export function ProjectsView({ onSettings }: { onSettings: () => void }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const [projects, setProjects] = useState<ProjectRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setProjects((await fetchProjects()).projects);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Erreur lors du chargement des projets.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (openId === null) void load();
  }, [openId, load]);

  const handleDelete = async (id: string) => {
    try {
      await deleteProject(id);
      setProjects((prev) => prev.filter((p) => p.id !== id));
      setPendingDeleteId(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Échec de la suppression.');
    }
  };

  if (openId !== null) {
    return <ProjectWorkspace key={openId} id={openId} onClose={() => setOpenId(null)} onSettings={onSettings} />;
  }

  return (
    <div className="mx-auto max-w-5xl space-y-8">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">Projets</h1>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
          Analysez un projet complet, traduisez-le entre Python et TypeScript, de Python vers JavaScript, Java, C++ ou Rust, de JavaScript vers TypeScript, de C ou C++ vers Rust, de Ruby, de Perl, de PHP, de R, de MATLAB ou de Java vers Python, de Java vers Kotlin, de C# vers Java ou Python, puis exportez le résultat dans un nouveau dossier.
        </p>
      </div>

      <ImportPanel onImported={setOpenId} />

      {loading ? (
        <LoadingState label="Lecture des projets…" />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void load()} />
      ) : projects.length === 0 ? (
        <EmptyState title="Aucun projet" description="Importez un dossier, une archive ou un projet de démonstration pour commencer." />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-500 dark:text-slate-400">
                <th className="px-4 py-3">Nom</th>
                <th className="px-4 py-3">Langages</th>
                <th className="px-4 py-3 text-right">Fichiers</th>
                <th className="px-4 py-3">Créé le</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {projects.map((project) => (
                <tr key={project.id}>
                  <td className="px-4 py-3">
                    {project.imported ? (
                      <button type="button" onClick={() => setOpenId(project.id)} className="font-medium text-blue-700 dark:text-blue-400 hover:underline">
                        {project.name}
                      </button>
                    ) : (
                      <span className="font-medium text-slate-900 dark:text-slate-100">{project.name}</span>
                    )}
                    <div className="break-all text-xs text-slate-500 dark:text-slate-400">
                      {project.imported ? project.description : 'Fiche sans fichiers, créée avant la Phase 2'}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-600 dark:text-slate-400">
                    {project.source_language ?? '—'} → {project.target_language ?? '—'}
                  </td>
                  <td className="px-4 py-3 text-right text-xs tabular-nums text-slate-600 dark:text-slate-400">{project.files_count ?? 0}</td>
                  <td className="px-4 py-3 text-xs tabular-nums text-slate-500 dark:text-slate-400">
                    {new Date(project.created_at).toLocaleString('fr-FR')}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {pendingDeleteId === project.id ? (
                      <div className="inline-flex items-center gap-2">
                        <button type="button" onClick={() => void handleDelete(project.id)} className="rounded-md bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-700">
                          Supprimer la copie
                        </button>
                        <button type="button" onClick={() => setPendingDeleteId(null)} className="rounded-md border border-slate-300 dark:border-slate-700 px-2.5 py-1 text-xs text-slate-700 dark:text-slate-300">
                          Garder
                        </button>
                      </div>
                    ) : (
                      <button
                        type="button"
                        onClick={() => setPendingDeleteId(project.id)}
                        aria-label={`Supprimer ${project.name}`}
                        className="rounded-md p-1.5 text-slate-500 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/40 dark:hover:text-red-400"
                      >
                        <Trash2 className="h-4 w-4" aria-hidden="true" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
