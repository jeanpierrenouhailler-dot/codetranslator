// Configuration video-studio de CodeTranslator.
// Doc : https://github.com/nouhailler/video-studio#readme
//
// L'application a besoin de son serveur local (API Express + moteur Python + sandbox) : elle n'est pas servie comme un
// site statique. video/demo-app.sh la copie dans un dossier neutre, la construit, puis la lance avec une base vide :
// les données réelles (data/) ne sont jamais ouvertes, et aucun chemin personnel n'apparaît à l'écran.
import { defineVideoConfig } from '@nouhailler/video-studio'
import presentation from './scenarios/presentation-fr'
import tutoriel from './scenarios/tutoriel-fr'

// Étapes du parcours de découverte (src/lib/progress.ts), déclarées « déjà annoncées » : la note flottante
// « Nouvelle découverte » ne couvre pas les boutons pendant la capture. Le parcours reste visible dans « Découvrir ».
const MILESTONES = [
  'first_translation', 'blocked_read', 'ir_seen', 'sandbox_compared', 'graph_explored',
  'three_directions', 'comparison_seen', 'diagnostic_understood', 'lab_tried',
]

export default defineVideoConfig({
  name: 'CodeTranslator',
  app: {
    build: 'sh video/demo-app.sh prepare',          // copie neutre + vite build (dans la copie, pas dans dist/)
    command: 'sh video/demo-app.sh serve {port}',   // serveur réel de l'application, base vide
  },
  driver: { type: 'runtime', url: '/', targetAttribute: 'data-demo-id' },
  layout: 'desktop',          // application web de bureau : capture 1440 × 900
  // La sandbox compile la source et la cible (rustc, tsc) : la première exécution peut dépasser 10 s.
  capture: { stepTimeoutMs: 30000, colorScheme: 'light' },
  scenarios: [presentation, tutoriel],
  validation: { sourceDirs: ['src'] },
  theme: {
    brand: 'CodeTranslator',
    logo: '../src/assets/logo.svg',
    colors: { accent: '#818cf8', accentLight: '#a5b4fc', accentDark: '#6366f1' },
  },
  preseed: () => ({
    'ct-theme': 'light',
    'ct-discovery': JSON.stringify({ done: [], directions: [], noticed: MILESTONES }),
  }),
  pronunciations: {
    fr: [
      [/CodeTranslator/g, 'Code Translator'],
      [/TypeScript/g, 'Type Script'],
      [/\bZIP\b/g, 'zip'],
      [/\bGitHub\b/g, 'Git Hub'],
    ],
  },
})
