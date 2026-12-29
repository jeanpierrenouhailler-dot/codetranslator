import { Bot, Code2, Eye, GraduationCap, Info, ShieldCheck, Unlock } from 'lucide-react';
import { LandingSection, Reveal, SectionHeading } from './shared';

const COMMITMENTS = [
  {
    icon: Eye,
    title: 'Transparence',
    text: 'Les constructions non prises en charge sont signalées et expliquées, avec l’endroit exact où elles se trouvent.',
    tone: 'text-accent bg-indigo-500/10',
  },
  {
    icon: ShieldCheck,
    title: 'Fiabilité',
    text: 'Les résultats sont contrôlés avec les outils du langage cible et, sur un projet, comparés à l’exécution dans une sandbox.',
    tone: 'text-success bg-teal-500/10',
  },
  {
    icon: Unlock,
    title: 'Liberté',
    text: 'Le moteur fonctionne sans IA obligatoire, et vos projets, réglages et historiques restent sur votre machine.',
    tone: 'text-transform bg-violet-500/10',
  },
];

/** "Une approche différente": the three commitments, and what a check does not prove. */
export function Commitments() {
  return (
    <LandingSection id="approche" labelledBy="approche-title" className="relative overflow-hidden rounded-[2rem] border border-line bg-surface px-5 py-12 sm:px-10 lg:px-14">
      <div aria-hidden="true" className="ct-hero-glow pointer-events-none absolute inset-0 opacity-60" />
      <div className="relative space-y-10">
        <SectionHeading
          id="approche-title"
          eyebrow="Une approche différente"
          title="Le moteur préfère refuser plutôt que deviner."
          lead="Une traduction approximative est pire qu’un refus clair : elle a l’air juste. CodeTranslator traduit ce qu’il sait traduire fidèlement, et dit pourquoi il s’arrête ailleurs."
        />
        <ul className="grid gap-5 md:grid-cols-3">
          {COMMITMENTS.map(({ icon: Icon, title, text, tone }) => (
            <Reveal as="li" key={title} className="rounded-2xl border border-line bg-canvas/70 p-6 backdrop-blur">
              <span className={`grid h-11 w-11 place-items-center rounded-2xl ${tone}`} aria-hidden="true">
                <Icon className="h-5 w-5" aria-hidden="true" />
              </span>
              <h3 className="mt-4 text-lg font-semibold text-ink">{title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
            </Reveal>
          ))}
        </ul>
        <p className="flex max-w-3xl items-start gap-2 text-sm leading-relaxed text-muted">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-accent" aria-hidden="true" />
          <span>
            Un code accepté par le compilateur est un code valide, pas la preuve qu’il se comporte comme l’original. Les comparaisons en sandbox
            décrivent ce qui a été observé ; elles ne remplacent ni la relecture ni vos tests.
          </span>
        </p>
      </div>
    </LandingSection>
  );
}

const AUDIENCES = [
  {
    icon: Code2,
    title: 'Développeurs',
    text: 'Explorez les transformations, comparez les langages et vérifiez les résultats.',
  },
  {
    icon: GraduationCap,
    title: 'Débutants et curieux',
    text: 'Découvrez comment fonctionne le code sans devoir maîtriser tous les langages.',
  },
  {
    icon: Bot,
    title: 'Utilisateurs du vibe coding',
    text: 'Comprenez mieux le code produit avec l’aide de l’IA et conservez la maîtrise de vos projets.',
  },
];

export function Audiences() {
  return (
    <LandingSection id="pour-qui" labelledBy="pour-qui-title" className="space-y-10">
      <SectionHeading id="pour-qui-title" eyebrow="Pour qui ?" title="Pour celles et ceux qui veulent comprendre." />
      <ul className="grid gap-5 md:grid-cols-3">
        {AUDIENCES.map(({ icon: Icon, title, text }, i) => (
          <Reveal as="li" key={title} className="relative overflow-hidden rounded-3xl border border-line bg-surface p-6 sm:p-7">
            <span aria-hidden="true" className="absolute -right-6 -top-6 select-none text-8xl font-bold text-ink/[0.04]">
              {i + 1}
            </span>
            <span className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white shadow-md" aria-hidden="true">
              <Icon className="h-5 w-5" aria-hidden="true" />
            </span>
            <h3 className="mt-5 text-lg font-semibold text-ink">{title}</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-muted">{text}</p>
          </Reveal>
        ))}
      </ul>
      <p className="max-w-3xl text-sm leading-relaxed text-muted">
        CodeTranslator aide à lire, comparer et vérifier du code. Il ne remplace pas un développeur et ne garantit pas la correction d’un code, qu’il
        ait été écrit par une personne ou par une IA.
      </p>
    </LandingSection>
  );
}
