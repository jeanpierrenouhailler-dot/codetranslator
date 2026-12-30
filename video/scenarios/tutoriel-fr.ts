// Tutoriel débutant de CodeTranslator (≈ 10 min). Chaque `narrate` est à la fois affiché et parlé.
// Cibles : attributs data-demo-id posés dans src/ (aucune logique modifiée).
// Tout ce qui est montré est réel : moteur local, compilateurs, sandbox Bubblewrap et projet de démonstration
// fourni (examples/projects/01-calcul), dans une copie de l'application avec une base vide (video/demo-app.sh).
import { defineScenario, type RuntimeStep } from '@nouhailler/video-studio'

export default defineScenario<RuntimeStep>({
  id: 'tutoriel-fr',
  video: {
    title: 'CodeTranslator : traduire, comprendre et vérifier du code',
    description: 'Tutoriel pour débutants : traduire un fichier, comprendre la transformation, comparer en sandbox, migrer un projet.',
    language: 'fr',
    voiceEnabled: true,
    resolution: { width: 1920, height: 1080 },
    fps: 30,
    clock: '2026-12-30T10:00:00+01:00',
    intro: {
      eyebrow: 'Tutoriel pour débutants',
      title: 'Traduire du code avec CodeTranslator',
      tagline: 'Traduire, comprendre, vérifier : un moteur local et déterministe',
      narration:
        'Bienvenue dans ce tutoriel consacré à CodeTranslator, une application libre qui traduit du code d’un langage de programmation vers un autre, directement sur votre ordinateur. ' +
        'En une dizaine de minutes, vous allez apprendre à traduire un premier fichier, à comprendre ce que le moteur a réellement produit, à vérifier le résultat dans un environnement isolé, puis à migrer un petit projet complet, de l’import jusqu’à l’export. ' +
        'Aucune connaissance préalable de l’application n’est nécessaire.',
    },
    outro: {
      title: 'À vous de traduire',
      bullets: [
        'Traduire un fichier et lire les cinq étapes du moteur',
        'Suivre chaque transformation, ligne par ligne',
        'Comparer les comportements dans la sandbox',
        'Migrer, valider et exporter un projet',
      ],
      links: [{ label: 'Code source et documentation', url: 'https://github.com/jeanpierrenouhailler-dot/codetranslator' }],
      narration:
        'Vous savez maintenant traduire un fichier, suivre chaque transformation, comparer les comportements dans la sandbox, et migrer un projet de l’import jusqu’à l’export. ' +
        'Retenez l’essentiel : CodeTranslator traduit un sous-ensemble de chaque langage, refuse plutôt que de deviner, et ne prouve jamais à votre place que deux programmes sont équivalents. Testez toujours le résultat. ' +
        'Le code source, la documentation et les instructions d’installation sous Linux se trouvent sur le dépôt GitHub du projet. ' +
        'Merci de votre attention, et bonnes traductions !',
    },
    firstChapter: 'Présentation',
  },
  scenario: {
    name: 'tutoriel-fr',
    label: 'Tutoriel CodeTranslator',
    steps: [
      // ── Présentation ─────────────────────────────────────────────────────
      { type: 'narrate', text: 'Voici la page d’accueil de CodeTranslator. Son slogan résume l’idée : le code change de langage, mais pas d’idée.' },
      {
        type: 'narrate',
        text: 'L’application s’adresse aux développeurs, aux étudiants, et à toute personne qui veut comprendre comment un programme s’écrit dans un autre langage. Son moteur est déterministe : le même code donne toujours la même traduction, sans intelligence artificielle.',
      },
      {
        type: 'narrate',
        text: 'Elle ne traduit pas tout. Chaque langage est couvert par un sous-ensemble, vérifié par plus de deux mille cas de test. Ce que le moteur ne sait pas traduire fidèlement est refusé et expliqué, jamais deviné. Ses dix-huit sens de traduction restent expérimentaux.',
      },

      // ── Découverte de l'interface ────────────────────────────────────────
      {
        type: 'highlight', target: 'barre-laterale',
        narrate: 'À gauche, la barre de navigation regroupe tous les écrans. La partie Atelier rassemble les outils de travail : traduire un fichier, migrer un projet, expérimenter au laboratoire, et découvrir le fonctionnement pas à pas.',
        video: { chapter: 'Découverte de l’interface', transition: 'fade' },
      },
      { type: 'highlight', target: 'nav-engine', narrate: 'La partie Suivi sert à garder un œil sur le moteur et sur votre activité. Commençons par l’état du moteur.' },
      { type: 'navigate', target: 'nav-engine', narrate: 'Ouvrons cette page.' },
      {
        type: 'highlight', target: 'etat-moteur-resume',
        narrate: 'Elle dit l’essentiel en clair. Le moteur de traduction est prêt. La sandbox, l’environnement isolé qui sert à exécuter le code, est disponible. L’assistance IA est désactivée, et le réseau est coupé : le serveur n’émet aucun appel sortant par défaut.',
      },
      { type: 'scroll', target: 'connecteurs', narrate: 'Plus bas, chaque langage a son connecteur, avec les sens de traduction qu’il permet. Tous sont marqués expérimentaux.' },
      { type: 'navigate', target: 'nav-dashboard', narrate: 'Le tableau de bord présente ces informations sous forme de chiffres.' },
      {
        type: 'highlight', target: 'indicateurs',
        narrate: 'On y lit le nombre de sens de traduction, les cas de la suite de conformité réussis, le nombre de connecteurs, et l’activité enregistrée dans la base locale.',
      },
      {
        type: 'highlight', target: 'graphe-langages',
        narrate: 'Le graphe des langages dessine chaque sens disponible par une flèche. Python concentre le plus de flèches : c’est le langage le plus relié, en entrée comme en sortie.',
      },
      { type: 'navigate', target: 'nav-settings', narrate: 'Un mot enfin sur les paramètres.' },
      {
        type: 'highlight', target: 'assistance-ia',
        narrate: 'L’assistance IA y est facultative, et désactivée par défaut. Le moteur de traduction n’en dépend jamais : tout ce que vous verrez dans ce tutoriel fonctionne sans elle.',
      },

      // ── Traduire un premier fichier ──────────────────────────────────────
      {
        type: 'navigate', target: 'nav-translate',
        narrate: 'Passons à l’essentiel : l’espace de traduction.',
        video: { chapter: 'Traduire un premier fichier', transition: 'fade' },
      },
      {
        type: 'highlight', target: 'sens-traduction',
        narrate: 'En haut, on choisit le sens. À gauche, le langage de départ, ici Python. À droite, le langage d’arrivée. Les langages barrés n’ont pas encore de connecteur depuis Python.',
      },
      { type: 'click', target: 'langue-vers-rust', narrate: 'Choisissons Rust. Un exemple adapté à ce sens se charge aussitôt dans l’éditeur.' },
      {
        type: 'highlight', target: 'panneau-source',
        narrate: 'À gauche, un petit programme Python : une fonction calcule une moyenne, et lève une erreur si la liste de notes est vide. Vous pourriez aussi coller ici votre propre code.',
      },
      { type: 'click', target: 'bouton-traduire', narrate: 'Cliquons sur Traduire.' },
      {
        type: 'highlight', target: 'etapes-traduction',
        narrate: 'Le moteur affiche ses cinq étapes : l’analyse du code source, la construction d’une représentation intermédiaire, la génération du code cible, la validation par l’outil du langage cible, et enfin le résultat.',
      },
      {
        type: 'highlight', target: 'panneau-cible',
        narrate: 'À droite, le code Rust produit. La mention « compilation : ok » indique que le vrai compilateur Rust l’a accepté.',
        video: { zoom: 1.15 },
      },
      {
        type: 'highlight', target: 'comprendre-resultat',
        narrate: 'Juste en dessous, la section « Comprendre le résultat » signale ce qui mérite votre attention. Ici, une différence entre les deux langages : la division entière de Python arrondit vers le bas, et le code Rust reproduit ce comportement.',
      },

      // ── Comprendre et vérifier ───────────────────────────────────────────
      {
        type: 'click', target: 'comprendre-lines',
        narrate: 'Pour aller plus loin, ouvrons « Ligne par ligne ». Chaque instruction de la source y est reliée à ce que le moteur a réellement écrit dans la cible, et non à un simple numéro de ligne.',
        video: { chapter: 'Comprendre et vérifier', transition: 'fade' },
      },
      { type: 'click', target: 'element-suivant', narrate: 'Le bouton Suivant parcourt ces correspondances une à une.' },
      {
        type: 'click', target: 'element-suivant',
        narrate: 'Voici une condition. En Python, elle lève une erreur quand la liste est vide. Dans la cible, elle devient un retour d’erreur explicite, surligné des deux côtés.',
      },
      {
        type: 'highlight', target: 'explication-transformation',
        narrate: 'Le panneau d’explication distingue deux sources : ce qui vient du moteur, marqué « donnée du moteur », et ce qui relève de l’explication pédagogique. Vous savez toujours d’où vient chaque phrase.',
      },
      {
        type: 'scroll', target: 'comparer-comportements',
        narrate: 'Mais un code qui compile ne se comporte pas forcément comme l’original. C’est le rôle de la comparaison dans la sandbox.',
      },
      {
        type: 'click', target: 'consentement-sandbox',
        narrate: 'Rien ne s’exécute sans votre accord : on coche d’abord l’autorisation. Le code tourne alors isolé, sans réseau ni accès à vos fichiers.',
      },
      { type: 'click', target: 'bouton-valider-sandbox', narrate: 'Lançons la validation : la source et la cible sont exécutées avec les mêmes appels.' },
      {
        type: 'highlight', target: 'verdict-validation',
        narrate: 'Le verdict s’affiche : aucune différence observée sur quinze cas comparés. Le rapport reste honnête : il décrit les cas exécutés, sans prouver que les deux programmes sont équivalents pour toutes les entrées.',
      },
      {
        type: 'click', target: 'exemple-refuse',
        narrate: 'Voyons maintenant ce qui se passe quand le moteur ne sait pas faire. Chargeons l’exemple refusé, en Python vers TypeScript.',
      },
      { type: 'click', target: 'bouton-traduire', narrate: 'Traduisons ce code, qui définit une classe.' },
      {
        type: 'highlight', target: 'traduction-refusee',
        narrate: 'La traduction est refusée, volontairement. Aucune approximation n’est générée. Ce que vous obtenez a donc été traduit fidèlement, ou pas du tout.',
      },
      {
        type: 'highlight', target: 'comprendre-resultat',
        narrate: 'L’explication indique la construction en cause : à la ligne un, une définition de classe que le moteur ne prend pas en charge. Il invite à réécrire ce passage avec des constructions acceptées.',
      },

      // ── Exemple pratique : migrer un projet ──────────────────────────────
      {
        type: 'navigate', target: 'nav-projects',
        narrate: 'Passons à un cas complet : la migration d’un projet entier.',
        video: { chapter: 'Exemple pratique : migrer un projet', transition: 'fade' },
      },
      {
        type: 'click', target: 'origine-demo',
        narrate: 'On peut importer un dossier, une archive, ou un dépôt Git. Pour ce tutoriel, prenons un projet de démonstration fourni avec l’application : une petite application de calcul en Python, à traduire en TypeScript.',
      },
      {
        type: 'click', target: 'bouton-importer',
        narrate: 'CodeTranslator travaille toujours sur une copie : le projet d’origine n’est jamais modifié. Importons-le.',
      },
      {
        type: 'highlight', target: 'projet-analyse',
        narrate: 'L’analyse dresse l’inventaire : quatre modules Python, tous sans blocage connu, et une dépendance externe, le module math, que le moteur sait remplacer.',
      },
      { type: 'click', target: 'onglet-projet-graph', narrate: 'L’onglet Dépendances dessine le graphe des imports.' },
      {
        type: 'highlight', target: 'projet-graphe',
        narrate: 'Chaque flèche relie un module à ce qu’il importe. Le fichier main est le point d’entrée, et la flèche en pointillé mène à la dépendance externe math.',
      },
      { type: 'click', target: 'onglet-projet-translation', narrate: 'Place à la traduction.' },
      { type: 'click', target: 'bouton-traduire-projet', narrate: 'Un clic sur « Traduire le projet » suffit à traiter tous les fichiers.' },
      {
        type: 'highlight', target: 'projet-traduit',
        narrate: 'Tous les modules sont traduits, et le projet TypeScript obtenu est accepté par le compilateur en mode strict. L’application le rappelle pourtant : l’équivalence n’est pas prouvée pour autant.',
      },
      { type: 'click', target: 'onglet-projet-validation', narrate: 'Vérifions donc les comportements, comme pour un fichier seul.' },
      { type: 'click', target: 'consentement-sandbox', narrate: 'Même principe : on autorise d’abord l’exécution isolée.' },
      { type: 'click', target: 'bouton-valider-sandbox', narrate: 'Puis on lance la validation du projet.' },
      {
        type: 'highlight', target: 'verdict-validation',
        narrate: 'Cette fois, aucune différence n’est observée sur quarante-cinq cas comparés, et les trois tests du projet réussissent, avant comme après la traduction.',
      },
      { type: 'click', target: 'onglet-projet-export', narrate: 'Dernière étape : l’export.' },
      {
        type: 'highlight', target: 'avertissement-export',
        narrate: 'Un avertissement rappelle qu’un projet exporté n’est pas un projet prouvé équivalent. Testez-le avant de vous en servir.',
      },
      { type: 'click', target: 'bouton-exporter', narrate: 'L’export crée un nouveau dossier dans l’espace de travail de l’application.' },
      {
        type: 'highlight', target: 'resultat-export',
        narrate: 'Seize fichiers sont écrits. Les fichiers d’origine restent identiques à l’import, et une archive zip est proposée au téléchargement.',
      },

      // ── Aller plus loin ──────────────────────────────────────────────────
      {
        type: 'navigate', target: 'nav-lab',
        narrate: 'Pour vous entraîner, ouvrez le laboratoire.',
        video: { chapter: 'Aller plus loin', transition: 'fade' },
      },
      {
        type: 'highlight', target: 'lab-exemple',
        narrate: 'Il propose de petits exemples classés par thème, avec un objectif et un niveau indicatif. Ici, trois variables et un calcul simple. L’application annonce même ce que le moteur donne pour cet exemple.',
      },
      { type: 'click', target: 'lab-traduire', narrate: 'Ce n’est pas une simulation : c’est le vrai moteur qui répond. Traduisons vers TypeScript.' },
      {
        type: 'highlight', target: 'lab-resultat',
        narrate: 'Le résultat confirme l’annonce, avec deux avertissements utiles : au-delà de deux puissance cinquante-trois, un entier perd des chiffres en TypeScript, et l’affichage d’un nombre décimal ou d’un booléen peut différer. Vous pouvez modifier le code et retraduire autant que vous le souhaitez.',
      },
      {
        type: 'navigate', target: 'nav-history',
        narrate: 'Tout ce que nous venons de faire est conservé dans l’historique, dans la base locale de l’application.',
      },
      { type: 'type', target: 'recherche-historique', text: 'Rust', narrate: 'Une recherche retrouve une demande en quelques lettres.' },
      { type: 'highlight', target: 'chronologie', narrate: 'Il ne reste ici que la traduction de Python vers Rust.' },
      { type: 'navigate', target: 'nav-learn', narrate: 'Enfin, la page Découvrir propose un parcours guidé, pour revoir chaque notion à votre rythme.' },
      {
        type: 'highlight', target: 'parcours',
        narrate: 'Les étapes que vous avez accomplies y sont cochées. Rien n’est noté, et ces étapes restent uniquement dans votre navigateur.',
      },
    ],
  },
})
