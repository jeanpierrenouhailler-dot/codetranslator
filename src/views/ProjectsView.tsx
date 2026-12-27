import { useCallback, useEffect, useState } from 'react';
import { ArrowRight, FolderKanban, Trash2 } from 'lucide-react';
import { CARD, Direction, PageHeader, PRIMARY } from '../components/ui';
import { languageColor } from '../lib/languages';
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

  const list = loading ? (
    <LoadingState label="Lecture des projets…" />
  ) : error ? (
    <ErrorState message={error} onRetry={() => void load()} />
  ) : projects.length === 0 ? (
    <EmptyState
      title="Aucun projet pour l’instant"
      description="Importez un dossier, une archive, un dépôt Git ou un projet de démonstration : vous verrez son graphe de dépendances, puis sa traduction."
    />
  ) : (
    <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {projects.map((project) => (
        <li key={project.id} className={`${CARD} relative flex flex-col gap-3 overflow-hidden p-4`}>
          <span
            aria-hidden="true"
            className="absolute inset-x-0 top-0 h-1"
            style={{
              background: `linear-gradient(90deg, ${languageColor(project.source_language ?? '')}, ${languageColor(project.target_language ?? '')})`,
            }}
          />
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0">
              <h3 className="truncate text-sm font-semibold text-ink" title={project.name}>{project.name}</h3>
              <p className="mt-0.5 break-all text-xs text-muted">
                {project.imported ? project.description : 'Fiche sans fichiers, créée avant la Phase 2'}
              </p>
            </div>
            <FolderKanban className="h-5 w-5 shrink-0 text-transform" aria-hidden="true" />
          </div>
          {project.source_language && project.target_language ? (
            <Direction source={project.source_language} target={project.target_language} />
          ) : (
            <p className="text-xs text-muted">Langages non définis</p>
          )}
          <dl className="grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-lg bg-raised px-2 py-1.5">
              <dt className="text-muted">Fichiers</dt>
              <dd className="font-semibold tabular-nums text-ink">{project.files_count ?? 0}</dd>
            </div>
            <div className="rounded-lg bg-raised px-2 py-1.5">
              <dt className="text-muted">Importé le</dt>
              <dd className="font-semibold tabular-nums text-ink">{new Date(project.created_at).toLocaleDateString('fr-FR')}</dd>
            </div>
          </dl>
          <div className="mt-auto flex items-center justify-between gap-2 pt-1">
            {project.imported ? (
              <button type="button" onClick={() => setOpenId(project.id)} className={`${PRIMARY} px-3 py-1.5 text-xs`}>
                Ouvrir <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            ) : (
              <span className="text-xs text-muted">Aucun fichier à ouvrir</span>
            )}
            {pendingDeleteId === project.id ? (
              <div className="inline-flex items-center gap-2">
                <button type="button" onClick={() => void handleDelete(project.id)} className="rounded-lg bg-red-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-red-700">
                  Supprimer la copie
                </button>
                <button type="button" onClick={() => setPendingDeleteId(null)} className="rounded-lg border border-line px-2.5 py-1 text-xs text-ink">
                  Garder
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => setPendingDeleteId(project.id)}
                aria-label={`Supprimer ${project.name}`}
                className="rounded-lg p-1.5 text-muted hover:bg-red-500/10 hover:text-danger"
              >
                <Trash2 className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </div>
        </li>
      ))}
    </ul>
  );

  return (
    <div className="mx-auto max-w-6xl space-y-8">
      <PageHeader
        eyebrow="Atelier"
        title="Projets"
        description="Un projet entier : importez-le, explorez son graphe de dépendances, traduisez-le fichier par fichier, comparez, validez en sandbox, puis exportez le résultat dans un nouveau dossier. L’original n’est jamais modifié."
      />
      <section aria-labelledby="projects-title" className="space-y-3">
        <h2 id="projects-title" className="text-base font-semibold text-ink">
          Vos projets {projects.length > 0 && <span className="font-normal text-muted">({projects.length})</span>}
        </h2>
        {list}
      </section>
      <ImportPanel onImported={setOpenId} />
    </div>
  );
}
