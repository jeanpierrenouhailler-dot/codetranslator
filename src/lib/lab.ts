/**
 * Examples of the laboratory: short demonstrations, separate from personal projects. Each one says what it
 * shows; its "expected" results per target are those of the real engine, checked by
 * tests/frontend/ui-logic.test.ts (status and warning codes): if the engine changes, the test fails and this
 * file is updated, never the other way round. Nothing here is run in the browser.
 */

export type LabLevel = 'débutant' | 'intermédiaire';
export type LabTopic =
  | 'variables'
  | 'types'
  | 'fonctions'
  | 'paramètres'
  | 'conditions'
  | 'boucles'
  | 'tableaux'
  | 'dictionnaires'
  | 'opérations'
  | 'retours';

export interface LabExpectation {
  status: 'completed' | 'blocked';
  /** Warning or error codes the engine gives for this example and this target, sorted. */
  codes: string[];
}

export interface LabExample {
  id: string;
  title: string;
  topic: LabTopic;
  /** What the example helps to see. */
  objective: string;
  level: LabLevel;
  source: string;
  defaultTarget: string;
  path: string;
  code: string;
  /** What the source code does, in plain words (about the source only, never about the translation). */
  explanation: string;
  /** What the engine really gives, per available target (checked by test). */
  expected: Record<string, LabExpectation>;
  /** A refusal shown on purpose. */
  refused?: boolean;
  /** A call proposed for the sandbox comparison (the person can change it). */
  call?: { function: string; args: unknown[] };
}

const MAIN = (body: string) => `\n\nif __name__ == "__main__":\n${body}`;

export const LAB_EXAMPLES: LabExample[] = [
  {
    id: 'variables',
    title: 'Ranger des valeurs',
    topic: 'variables',
    objective: 'Voir comment une variable et un calcul simple passent d’un langage à l’autre.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/variables.py',
    code: `def total_panier() -> float:\n    prix = 12.5\n    quantite = 3\n    total = prix * quantite\n    return total${MAIN('    print(total_panier())\n')}`,
    explanation: 'Trois noms reçoivent des valeurs : un prix, une quantité, puis leur produit, renvoyé par la fonction.',
    call: { function: 'total_panier', args: [] },
    expected: { typescript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: ['INTEGER_PRECISION'] }, cpp: { status: 'completed', codes: ['INTEGER_PRECISION'] }, rust: { status: 'completed', codes: ['INTEGER_PRECISION'] } },
  },
  {
    id: 'types',
    title: 'Des types annoncés',
    topic: 'types',
    objective: 'Observer ce que deviennent les annotations de type (entier, texte, booléen) dans la cible.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'java',
    path: 'laboratoire/types.py',
    code: `def decrire(age: int, nom: str, actif: bool) -> str:\n    if actif:\n        return nom + " a " + str(age) + " ans"\n    return nom + " est inactif"${MAIN('    print(decrire(30, "Ada", True))\n')}`,
    explanation: 'La fonction annonce le type de chaque paramètre et de son résultat, puis assemble un texte.',
    call: { function: 'decrire', args: [30, "Ada", true] },
    expected: { typescript: { status: 'completed', codes: ['TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: [] }, cpp: { status: 'completed', codes: [] }, rust: { status: 'completed', codes: [] } },
  },
  {
    id: 'fonctions',
    title: 'Une fonction en appelle une autre',
    topic: 'fonctions',
    objective: 'Suivre deux fonctions et l’appel de l’une par l’autre.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/fonctions.py',
    code: `def carre(x: int) -> int:\n    return x * x\n\n\ndef somme_des_carres(a: int, b: int) -> int:\n    return carre(a) + carre(b)${MAIN('    print(somme_des_carres(3, 4))\n')}`,
    explanation: '« carre » multiplie un nombre par lui-même ; « somme_des_carres » s’en sert deux fois et additionne.',
    call: { function: 'somme_des_carres', args: [3, 4] },
    expected: { typescript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: ['INTEGER_PRECISION'] }, cpp: { status: 'completed', codes: ['INTEGER_PRECISION'] }, rust: { status: 'completed', codes: ['INTEGER_PRECISION'] } },
  },
  {
    id: 'parametres',
    title: 'Paramètres et valeur par défaut',
    topic: 'paramètres',
    objective: 'Voir comment un paramètre facultatif est rendu dans la cible.',
    level: 'intermédiaire',
    source: 'python',
    defaultTarget: 'java',
    path: 'laboratoire/parametres.py',
    code: `def prix_ttc(prix: float, taux: float = 0.2) -> float:\n    return prix * (1 + taux)${MAIN('    print(prix_ttc(100.0))\n    print(prix_ttc(100.0, 0.055))\n')}`,
    explanation: 'Le taux vaut 0,2 si on ne le donne pas ; le second appel en donne un autre.',
    call: { function: 'prix_ttc', args: [100.0] },
    expected: { typescript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: [] }, cpp: { status: 'completed', codes: [] }, rust: { status: 'completed', codes: [] } },
  },
  {
    id: 'conditions',
    title: 'Choisir selon une condition',
    topic: 'conditions',
    objective: 'Comparer un « si / sinon si / sinon » dans deux langages.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/conditions.py',
    code: `def mention(note: float) -> str:\n    if note >= 16:\n        return "très bien"\n    elif note >= 12:\n        return "bien"\n    else:\n        return "à revoir"${MAIN('    print(mention(14.5))\n')}`,
    explanation: 'Selon la note, la fonction renvoie l’une de trois mentions ; le premier test vrai l’emporte.',
    call: { function: 'mention', args: [14.5] },
    expected: { typescript: { status: 'completed', codes: [] }, javascript: { status: 'completed', codes: [] }, java: { status: 'completed', codes: [] }, cpp: { status: 'completed', codes: [] }, rust: { status: 'completed', codes: [] } },
  },
  {
    id: 'boucles',
    title: 'Répéter avec une boucle',
    topic: 'boucles',
    objective: 'Voir une boucle « for … in range » devenir la boucle de la cible.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/boucles.py',
    code: `def factorielle(n: int) -> int:\n    resultat = 1\n    for i in range(2, n + 1):\n        resultat = resultat * i\n    return resultat${MAIN('    print(factorielle(5))\n')}`,
    explanation: 'La boucle multiplie le résultat par 2, 3, … jusqu’à n.',
    call: { function: 'factorielle', args: [5] },
    expected: { typescript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: ['INTEGER_PRECISION'] }, cpp: { status: 'completed', codes: ['INTEGER_PRECISION'] }, rust: { status: 'completed', codes: ['INTEGER_PRECISION'] } },
  },
  {
    id: 'tant-que',
    title: 'Répéter tant que…',
    topic: 'boucles',
    objective: 'Comparer une boucle « while » et son compteur.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'cpp',
    path: 'laboratoire/tant_que.py',
    code: `def compte_a_rebours(n: int) -> int:\n    etapes = 0\n    while n > 0:\n        n = n - 1\n        etapes = etapes + 1\n    return etapes${MAIN('    print(compte_a_rebours(4))\n')}`,
    explanation: 'Tant que n est positif, on le diminue et on compte les tours.',
    call: { function: 'compte_a_rebours', args: [4] },
    expected: { typescript: { status: 'completed', codes: ['TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: [] }, cpp: { status: 'completed', codes: [] }, rust: { status: 'completed', codes: [] } },
  },
  {
    id: 'tableaux',
    title: 'Parcourir une liste',
    topic: 'tableaux',
    objective: 'Voir une liste de nombres et son parcours dans la cible.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/listes.py',
    code: `def moyenne(notes: list[float]) -> float:\n    total = 0.0\n    for n in notes:\n        total = total + n\n    return total / len(notes)${MAIN('    print(moyenne([12.0, 15.5, 9.0]))\n')}`,
    explanation: 'On additionne chaque note de la liste, puis on divise par le nombre de notes.',
    call: { function: 'moyenne', args: [[12.0, 15.5, 9.0]] },
    expected: { typescript: { status: 'completed', codes: ['TEXT_REPRESENTATION', 'ZERO_DIVISION_MESSAGE'] }, javascript: { status: 'completed', codes: ['TEXT_REPRESENTATION', 'ZERO_DIVISION_MESSAGE'] }, java: { status: 'completed', codes: [] }, cpp: { status: 'completed', codes: [] }, rust: { status: 'completed', codes: [] } },
  },
  {
    id: 'operations',
    title: 'Opérations sur des entiers',
    topic: 'opérations',
    objective: 'Voir ce que deviennent la division entière et le reste quand un nombre est négatif.',
    level: 'intermédiaire',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/operations.py',
    code: `def operations(a: int, b: int) -> None:\n    print(a + b)\n    print(a - b)\n    print(a * b)\n    print(a // b)\n    print(a % b)${MAIN('    operations(7, -2)\n')}`,
    explanation: 'Cinq opérations sur 7 et −2 : somme, différence, produit, division entière et reste.',
    call: { function: 'operations', args: [7, -2] },
    expected: { typescript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, javascript: { status: 'completed', codes: ['INTEGER_PRECISION', 'TEXT_REPRESENTATION'] }, java: { status: 'completed', codes: ['INTEGER_PRECISION'] }, cpp: { status: 'completed', codes: ['INTEGER_PRECISION'] }, rust: { status: 'completed', codes: ['INTEGER_PRECISION'] } },
  },
  {
    id: 'retours',
    title: 'Plusieurs façons de sortir',
    topic: 'retours',
    objective: 'Suivre plusieurs « return » dans une même fonction.',
    level: 'débutant',
    source: 'python',
    defaultTarget: 'rust',
    path: 'laboratoire/retours.py',
    code: `def signe(x: int) -> str:\n    if x > 0:\n        return "positif"\n    if x < 0:\n        return "négatif"\n    return "nul"${MAIN('    print(signe(-3))\n')}`,
    explanation: 'La fonction s’arrête au premier « return » atteint.',
    call: { function: 'signe', args: [-3] },
    expected: { typescript: { status: 'completed', codes: [] }, javascript: { status: 'completed', codes: [] }, java: { status: 'completed', codes: [] }, cpp: { status: 'completed', codes: [] }, rust: { status: 'completed', codes: [] } },
  },
  {
    id: 'dictionnaire-refuse',
    title: 'Un dictionnaire (refusé)',
    topic: 'dictionnaires',
    objective: 'Voir le moteur refuser une construction hors de son sous-ensemble, et dire pourquoi.',
    level: 'intermédiaire',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/dictionnaire.py',
    code: `def compter(mots: list[str]) -> dict[str, int]:\n    compte: dict[str, int] = {}\n    for m in mots:\n        compte[m] = compte.get(m, 0) + 1\n    return compte${MAIN('    print(compter(["a", "b", "a"]))\n')}`,
    explanation: 'La fonction compte combien de fois chaque mot apparaît, dans un dictionnaire mot → nombre.',
    expected: { typescript: { status: 'blocked', codes: ['TYPE_MAPPING_UNCERTAIN', 'UNSUPPORTED_CONSTRUCT'] }, javascript: { status: 'blocked', codes: ['TYPE_MAPPING_UNCERTAIN', 'UNSUPPORTED_CONSTRUCT'] }, java: { status: 'blocked', codes: ['TYPE_MAPPING_UNCERTAIN', 'UNSUPPORTED_CONSTRUCT'] }, cpp: { status: 'blocked', codes: ['TYPE_MAPPING_UNCERTAIN', 'UNSUPPORTED_CONSTRUCT'] }, rust: { status: 'blocked', codes: ['TYPE_MAPPING_UNCERTAIN', 'UNSUPPORTED_CONSTRUCT'] } },
    refused: true,
  },
  {
    id: 'classe-refusee',
    title: 'Une classe (refusée)',
    topic: 'types',
    objective: 'Voir un autre refus : les classes Python ne font pas partie du sous-ensemble de ces sens.',
    level: 'intermédiaire',
    source: 'python',
    defaultTarget: 'typescript',
    path: 'laboratoire/classe.py',
    code: `class Compte:\n    def __init__(self, solde: int) -> None:\n        self.solde = solde\n`,
    explanation: 'Une classe « Compte » qui garde un solde.',
    expected: { typescript: { status: 'blocked', codes: ['UNSUPPORTED_CONSTRUCT'] }, javascript: { status: 'blocked', codes: ['UNSUPPORTED_CONSTRUCT'] }, java: { status: 'blocked', codes: ['UNSUPPORTED_CONSTRUCT'] }, cpp: { status: 'blocked', codes: ['UNSUPPORTED_CONSTRUCT'] }, rust: { status: 'blocked', codes: ['UNSUPPORTED_CONSTRUCT'] } },
    refused: true,
  },
  {
    id: 'js-types',
    title: 'Du JavaScript vers TypeScript',
    topic: 'types',
    objective: 'Voir les types que le moteur ajoute quand la source n’en a pas.',
    level: 'intermédiaire',
    source: 'javascript',
    defaultTarget: 'typescript',
    path: 'laboratoire/remise.js',
    code: `function remise(prix, pourcent) {\n  const reduction = prix * pourcent / 100;\n  return prix - reduction;\n}\n\nconsole.log(remise(80, 25));\n`,
    explanation: 'La fonction calcule un prix après une remise en pourcentage.',
    call: { function: 'remise', args: [80, 25] },
    expected: { typescript: { status: 'completed', codes: [] } },
  },
  {
    id: 'c-tableau',
    title: 'Un tableau en C vers Rust',
    topic: 'tableaux',
    objective: 'Voir un tableau de taille fixe et sa boucle en Rust.',
    level: 'intermédiaire',
    source: 'c',
    defaultTarget: 'rust',
    path: 'laboratoire/somme.c',
    code: `#include <stdio.h>\n\nint somme(const int valeurs[], int n) {\n    int total = 0;\n    for (int i = 0; i < n; i++) {\n        total += valeurs[i];\n    }\n    return total;\n}\n\nint main(void) {\n    int notes[4] = {12, 15, 9, 18};\n    printf("%d\\n", somme(notes, 4));\n    return 0;\n}\n`,
    explanation: 'La fonction additionne les n premières valeurs d’un tableau d’entiers.',
    expected: { rust: { status: 'completed', codes: [] } },
  },
];

export function labExample(id: string): LabExample | undefined {
  return LAB_EXAMPLES.find((e) => e.id === id);
}

export const TOPIC_LABEL: Record<LabTopic, string> = {
  variables: 'Variables',
  types: 'Types',
  fonctions: 'Fonctions',
  paramètres: 'Paramètres',
  conditions: 'Conditions',
  boucles: 'Boucles',
  tableaux: 'Tableaux et listes',
  dictionnaires: 'Dictionnaires',
  opérations: 'Opérations',
  retours: 'Retours',
};
