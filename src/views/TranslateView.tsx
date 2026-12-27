import { useEffect, useState } from 'react';
import {
  ArrowLeftRight,
  Check,
  CheckCircle2,
  Copy,
  FileCode2,
  Play,
  ShieldAlert,
} from 'lucide-react';
import { CodeSurface } from '../components/CodeSurface';
import { NoticeBanner } from '../components/StatusView';
import {
  fetchExampleIr,
  fetchSandbox,
  requestAnalysis,
  requestTranslationPreview,
  validateIrDocument,
  validateSnippet,
} from '../lib/api';
import { ValidationLauncher } from '../components/ValidationLauncher';
import { ValidationReport } from '../components/ValidationReport';
import type { CallCase, SandboxStatus, ValidationResponse } from '../types/validation';
import type { IRValidationResult, TranslationOutcome } from '../types/api';

const PYTHON_SAMPLE = `import math

# Exemple : calcul déterministe Python -> IR -> TypeScript
def hypotenuse(a: float, b: float) -> float:
    return math.sqrt(a * a + b * b)


def sum_even(limit: int) -> int:
    total: int = 0
    for i in range(0, limit, 2):
        total += i
    return total
`;

const PYTHON_RUST_SAMPLE = `# Exemple : Python -> Rust ; une exception devient un pyrt::Result, une liste une référence partagée
def moyenne(notes: list[float]) -> float:
    if len(notes) == 0:
        raise ValueError("aucune note")
    total = 0.0
    for n in notes:
        total += n
    return total / len(notes)


def mention(m: float) -> str:
    if m >= 16:
        return "très bien"
    elif m >= 12:
        return "bien"
    return "passable"


def bilan(notes: list[float]) -> str:
    try:
        m = moyenne(notes)
        return str(m) + " (" + mention(m) + ")"
    except ValueError as err:
        return "erreur : " + str(err)


if __name__ == "__main__":
    classe = [12.5, 15.0, 17.5]
    classe.append(9.0)
    print("moyenne", bilan(classe))
    print(bilan([]), len("élève"), 7 // -2, -7 % 3)
    print(moyenne([]))
`;

const TS_SAMPLE = `// Exemple : calcul déterministe TypeScript -> IR -> Python
export function sumEven(limit: number): number {
  let total: number = 0;
  for (let i = 0; i < limit; i += 2) {
    total += i;
  }
  return total;
}

export function safePos(x: number): number {
  try {
    if (x < 0) {
      throw new Error("Valeur négative");
    }
    return x;
  } catch (err) {
    return -1;
  }
}
`;

const JS_SAMPLE = `// Exemple : JavaScript -> TypeScript ; les types viennent de la JSDoc, des valeurs et des appels
/**
 * Moyenne des valeurs.
 * @param {number[]} values
 */
export function mean(values) {
  if (values.length === 0) {
    throw new RangeError("tableau vide");
  }
  let total = 0;
  for (const v of values) {
    total += v;
  }
  return total / values.length;
}

function label(score, unit = "pts") {
  if (score >= 10) {
    return "bon : " + score + " " + unit;
  }
  return "faible : " + score + " " + unit;
}

export function report(a) {
  return label(mean([a, a * 2, 12]));
}
`;

const C_SAMPLE = `// Exemple : C -> Rust ; chaque conversion implicite du C devient explicite
#include <stdio.h>

#define N 5

/* Somme des éléments d'un tableau. */
long sum(const int values[], int n) {
    long total = 0;
    for (int i = 0; i < n; i++) {
        total += values[i];
    }
    return total;
}

unsigned int hash(unsigned int x) {
    return x * 2654435761u;
}

int main(void) {
    int data[N] = {3, 1, 4, 1, 5};
    printf("somme = %ld, moyenne = %.2f\\n", sum(data, N), (double) sum(data, N) / N);
    printf("hash = %u\\n", hash(42));
    return 0;
}
`;

const JAVA_SAMPLE = `// Exemple : Java -> Kotlin ou Python ; classes, exceptions et conversions implicites gardent la sémantique de Java 21
import java.util.ArrayList;
import java.util.List;

public class Notes {
    static final int SEUIL = 10;

    static double moyenne(int[] notes) {
        if (notes.length == 0) {
            throw new IllegalArgumentException("aucune note");
        }
        long somme = 0;
        for (int n : notes) {
            somme += n;
        }
        return (double) somme / notes.length;
    }

    static String mention(int note) {
        return switch (note / 4) {
            case 4, 5 -> "très bien";
            case 3 -> "bien";
            default -> "insuffisant";
        };
    }

    public static void main(String[] args) {
        int[] notes = {12, 17, 8, 10};
        List<Integer> admis = new ArrayList<>();
        for (int i = 0; i < notes.length; i++) {
            if (notes[i] >= SEUIL) {
                admis.add(notes[i]);
            }
            System.out.println((i + 1) + ". " + notes[i] + " " + mention(notes[i]));
        }
        System.out.printf("moyenne %.2f, admis %s%n", moyenne(notes), admis);
        try {
            moyenne(new int[0]);
        } catch (IllegalArgumentException e) {
            System.out.println("erreur : " + e.getMessage());
        }
    }
}
`;

const R_SAMPLE = `# Exemple : R -> Python ; vecteurs, NA, listes, tryCatch et affichage gardent la sémantique de R 4.5
SEUIL <- 10

moyenne <- function(notes) {
  if (length(notes) == 0) stop("aucune note")
  mean(notes, na.rm = TRUE)
}

mention <- function(m) {
  if (m >= 16) "très bien"
  else if (m >= 12) "bien"
  else if (m >= SEUIL) "passable"
  else "insuffisant"
}

classe <- list(Ana = c(12, 17, 8.5), Leo = c(18, NA, 16), Zoe = numeric(0))
for (nom in names(classe)) {
  res <- tryCatch({
    m <- moyenne(classe[[nom]])
    sprintf("%-4s %5.2f %s", nom, m, mention(m))
  }, error = function(e) paste(nom, ":", conditionMessage(e)))
  cat(res, "\\n")
}
x <- c(a = 1, b = 2, c = 3)
print(x * 2)
print(rev(seq(2, 10, by = 2)))
print(sapply(1:5, function(i) i^2))
print(paste0("n", 1:3, collapse = "+"))
print(5 %/% 2); print(-5 %% 3); print(1:3 + 0.5)
`;

const MATLAB_SAMPLE = `% Exemple : MATLAB -> Python ; matrices, cellules, structures et affichage gardent la sémantique d'Octave 9
noms = {'Ana', 'Leo', 'Zoe'};
notes = [12 17 8.5; 18 11 16; 9 7 10];
moyennes = mean(notes, 2)'
for k = 1:numel(noms)
  m = moyennes(k);
  if m >= 14
    texte = 'bien';
  elseif m >= 10
    texte = 'passable';
  else
    texte = 'insuffisant';
  end
  fprintf('%-4s %5.2f %s\\n', noms{k}, m, texte);
end
[meilleure, qui] = max(moyennes);
fprintf('Meilleure moyenne : %s (%.2f)\\n', noms{qui}, meilleure);
resultat = struct('nom', noms{qui}, 'notes', notes(qui, :))
carres = arrayfun(@(x) x^2, 1:5)
au_dessus = notes(notes > 10)'
A = [2 1; 1 3];
B = A * A'
try
  notes(4, 1)
catch err
  disp(err.message)
end
`;

const CSHARP_SAMPLE = `// Exemple : C# -> Java ou Python ; formats, divisions, listes et exceptions gardent la sémantique de .NET 10
using System;
using System.Collections.Generic;
using System.Text;

namespace Ecole
{
    public class Eleve
    {
        public string Nom { get; }
        public List<double> Notes { get; } = new List<double>();

        public Eleve(string nom)
        {
            Nom = nom;
        }

        public double Moyenne()
        {
            if (Notes.Count == 0)
            {
                throw new InvalidOperationException($"{Nom} n'a aucune note");
            }
            double somme = 0;
            foreach (double n in Notes)
            {
                somme += n;
            }
            return somme / Notes.Count;
        }
    }

    public static class Program
    {
        public static string Mention(double moyenne) => ((int)moyenne / 2) switch
        {
            7 or 8 or 9 or 10 => "bien",
            5 or 6 => "passable",
            _ => "insuffisant",
        };

        public static void Main(string[] args)
        {
            var classe = new List<Eleve> { new Eleve("Ana"), new Eleve("Léo"), new Eleve("Zoé") };
            double[][] notes = { new[] { 12, 17, 8.5 }, new[] { 18.0, 11, 16 }, new double[0] };
            for (int i = 0; i < classe.Count; i++)
            {
                classe[i].Notes.AddRange(notes[i]);
            }
            foreach (Eleve e in classe)
            {
                try
                {
                    double m = e.Moyenne();
                    Console.WriteLine($"{e.Nom,-4}|{m,6:F2}|{Mention(m)}");
                }
                catch (InvalidOperationException ex)
                {
                    Console.WriteLine("Erreur : " + ex.Message);
                }
            }
            var sb = new StringBuilder();
            for (int k = 1; k <= 3; k++)
            {
                sb.Append(k / 3.0).Append(' ');
            }
            Console.WriteLine(sb.ToString().TrimEnd());
            Console.WriteLine($"{1e15} {1e16} {0.1 + 0.2} {(float)(1 / 3.0)} {Math.Round(2.5)} {-7 / 2} {-7 % 2}");
            Console.WriteLine($"{12345.678:N1} {0.256:P0} {255:X4} {int.Parse(" 42 ") * 2}");
            int[] tableau = { 3, 1, 2 };
            Console.WriteLine(tableau[3]);
        }
    }
}
`;

const PHP_SAMPLE = `<?php
// Exemple : PHP -> Python ; tableaux, chaînes d'octets, conversions et exceptions gardent la sémantique de PHP 8.4
declare(strict_types=1);

const SEUIL = 10;

function moyenne(array $notes): float {
    if (count($notes) === 0) {
        throw new InvalidArgumentException("aucune note");
    }
    return array_sum($notes) / count($notes);
}

function mention(float $m): string {
    return match (true) {
        $m >= 16 => "très bien",
        $m >= 12 => "bien",
        $m >= SEUIL => "passable",
        default => "insuffisant",
    };
}

$classe = ["Ana" => [12, 17, 8.5], "Léo" => [18, 16], "Zoé" => []];
foreach ($classe as $nom => $notes) {
    try {
        $m = moyenne($notes);
        printf("%-4s %5.2f %s\\n", $nom, $m, mention($m));
    } catch (InvalidArgumentException $e) {
        echo "$nom : ", $e->getMessage(), "\\n";
    }
}
echo strlen("é"), " ", "10" == "1e1" ? "égaux" : "différents", " ", intdiv(7, 2), " ", 7 / 2, "\\n";
`;

const PERL_SAMPLE = `#!/usr/bin/perl
# Exemple : Perl -> Python ; nombres-chaînes, undef, die/eval et affichage gardent la sémantique de Perl
use strict;
use warnings;
use List::Util qw(sum max);
use constant SEUIL => 10;

sub moyenne {
    my @notes = @_;
    return 0 unless @notes;
    return sum(@notes) / @notes;
}

sub mention {
    my $note = shift;
    if ($note >= 16) { return "très bien" }
    elsif ($note >= 12) { return "bien" }
    return "insuffisant";
}

sub bilan {
    my @notes = @_;
    my @admis = grep { $_ >= SEUIL } @notes;
    my $texte = @notes ? sprintf("%.2f", moyenne(@notes)) : "aucune";
    return scalar(@admis) . "/" . scalar(@notes) . " admis, moyenne $texte";
}

sub diviser {
    my ($a1, $b1) = @_;
    my $r = eval { $a1 / $b1 };
    return defined $r ? $r : "erreur : $@";
}

sub main {
    my @notes = (12, 17, 8, 10);
    print bilan(@notes), "\\n";
    print bilan(), "\\n";
    my $i = 0;
    for my $n (@notes) {
        $i++;
        print "$i. $n ", mention($n), "\\n";
    }
    print join(" ", diviser(7, 2), diviser(-7, 2), max(@notes), 10 / 3, 1e21), "\\n";
    print diviser(1, 0);
}

main() unless caller;
`;

const RUBY_SAMPLE = `# Exemple : Ruby -> Python ; nil, blocs, intervalles et exceptions gardent la sémantique de Ruby
SEUIL = 10

def moyenne(notes)
  return nil if notes.empty?
  notes.sum.to_f / notes.size
end

def mention(note)
  case note
  when 16..20 then "très bien"
  when 12...16 then "bien"
  when 10...12 then "passable"
  else "insuffisant"
  end
end

def bilan(notes)
  admis = notes.select { |n| n >= SEUIL }
  m = moyenne(notes)
  texte = m.nil? ? "aucune" : m.round(2).to_s
  "#{admis.length}/#{notes.length} admis, moyenne #{texte}"
end

def diviser(a, b)
  a / b
rescue ZeroDivisionError => e
  "erreur : #{e.message}"
end

if __FILE__ == $0
  notes = [12, 17, 8, 10]
  puts bilan(notes)
  puts bilan([])
  notes.each_with_index { |n, i| puts "#{i + 1}. #{n} #{mention(n)}" }
  p diviser(7, 2), diviser(-7, 2), diviser(1, 0), 7.0 / 2
end
`;

const CPP_SAMPLE = `// Exemple : C++ -> Rust ; références, vecteurs et structures deviennent des emprunts, des Vec et des struct
#include <algorithm>
#include <iostream>
#include <vector>
using namespace std;

struct Account {
    int balance;
    int operations = 0;

    Account(int initial) : balance(initial) {}

    bool withdraw(int amount) {
        if (amount > balance) return false;
        balance -= amount;
        operations++;
        return true;
    }
};

void normalize(vector<int>& values, int floor = 0) {
    for (auto& v : values) {
        v = max(v, floor);
    }
    sort(values.begin(), values.end());
}

int main() {
    vector<int> data = {3, -1, 4, 1, 5};
    normalize(data);
    Account account(10);
    for (int v : data) {
        account.withdraw(v);
    }
    cout << "solde = " << account.balance << ", opérations = " << account.operations << endl;
    cout << "moyenne = " << account.balance / 3.0 << endl;
    return 0;
}
`;

export function TranslateView({ isDark }: { isDark: boolean }) {
  const [tab, setTab] = useState<'workspace' | 'ir'>('workspace');
  const [sourceLang, setSourceLang] = useState('python');
  const [targetLang, setTargetLang] = useState('typescript');
  const [filePath, setFilePath] = useState('examples/math_utils.py');
  const [sourceCode, setSourceCode] = useState(PYTHON_SAMPLE);
  const [busy, setBusy] = useState<'analyze' | 'preview' | 'ir' | null>(null);
  const [outcome, setOutcome] = useState<TranslationOutcome | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [showIrJson, setShowIrJson] = useState(false);
  const [copied, setCopied] = useState(false);

  const [sandbox, setSandbox] = useState<SandboxStatus | null>(null);
  const [validation, setValidation] = useState<ValidationResponse | null>(null);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [validationRun, setValidationRun] = useState<AbortController | null>(null);

  useEffect(() => {
    void fetchSandbox().then(setSandbox).catch(() => setSandbox(null));
  }, []);

  // A report describes one translation: it disappears with it.
  useEffect(() => {
    setValidation(null);
    setValidationError(null);
  }, [outcome, sourceCode]);

  useEffect(() => () => validationRun?.abort(), [validationRun]);

  const [irText, setIrText] = useState('');
  const [irResult, setIrResult] = useState<IRValidationResult | null>(null);

  useEffect(() => {
    void fetchExampleIr()
      .then((json) => setIrText(json))
      .catch(() => {
        setIrText('{\n  "schema_version": "0.3.0"\n}');
      });
  }, []);

  // Only Python and TypeScript translate into each other: other directions have no way back.
  const canSwap = !['javascript', 'c', 'cpp', 'ruby', 'perl', 'java', 'php', 'r', 'matlab', 'csharp'].includes(sourceLang) && !['javascript', 'java', 'cpp', 'rust', 'kotlin'].includes(targetLang);

  const handleSwapDirection = () => {
    if (!canSwap) return;
    const nextSrc = targetLang === 'demo-exp' ? 'python' : targetLang;
    const nextDst = sourceLang === 'demo-exp' ? 'typescript' : sourceLang;
    if (nextSrc === nextDst) return;
    setSourceLang(nextSrc);
    setTargetLang(nextDst);
    if (outcome?.translated_code) {
      setSourceCode(outcome.translated_code);
    } else {
      setSourceCode(nextSrc === 'python' ? PYTHON_SAMPLE : TS_SAMPLE);
    }
    setFilePath(nextSrc === 'python' ? 'examples/math_utils.py' : 'examples/math_utils.ts');
    setOutcome(null);
    setRequestError(null);
  };

  const handleSourceLangChange = (val: string) => {
    setSourceLang(val);
    if (val === 'python' && ['python', 'kotlin'].includes(targetLang)) setTargetLang('typescript');
    if (val === 'typescript' && ['typescript', 'javascript', 'java', 'cpp', 'rust', 'kotlin'].includes(targetLang)) setTargetLang('python');
    if (val === 'java') setTargetLang('kotlin');
    if (val === 'csharp') setTargetLang('java');
    if (val === 'javascript') setTargetLang('typescript');
    if (val === 'c' || val === 'cpp') setTargetLang('rust');
    if (val === 'ruby' || val === 'perl' || val === 'php' || val === 'r' || val === 'matlab') setTargetLang('python');
    setFilePath(
      { python: 'examples/math_utils.py', typescript: 'examples/math_utils.ts', javascript: 'examples/stats.js', c: 'examples/stats.c', cpp: 'examples/account.cpp', ruby: 'examples/notes.rb', perl: 'examples/notes.pl', java: 'examples/Notes.java', php: 'examples/notes.php', r: 'examples/notes.R', matlab: 'examples/notes.m', csharp: 'examples/Notes.cs' }[val] ??
        'examples/sample.ctdemo',
    );
    setOutcome(null);
  };

  const handleAnalyze = async () => {
    setBusy('analyze');
    setRequestError(null);
    setOutcome(null);
    try {
      const res = await requestAnalysis({
        source_language: sourceLang,
        file_path: filePath,
        content: sourceCode,
      });
      setOutcome(res);
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Erreur d’analyse.');
    } finally {
      setBusy(null);
    }
  };

  const handleTranslate = async () => {
    setBusy('preview');
    setRequestError(null);
    setOutcome(null);
    setCopied(false);
    try {
      const res = await requestTranslationPreview({
        source_language: sourceLang,
        target_language: targetLang,
        file_path: filePath,
        content: sourceCode,
        use_ai: false,
      });
      setOutcome(res);
    } catch (err) {
      setRequestError(err instanceof Error ? err.message : 'Erreur de traduction.');
    } finally {
      setBusy(null);
    }
  };

  const handleCopyOutput = async () => {
    if (!outcome?.translated_code) return;
    await navigator.clipboard.writeText(outcome.translated_code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  };

  const handleValidation = async (cases: CallCase[]) => {
    const controller = new AbortController();
    setValidationRun(controller);
    setValidation(null);
    setValidationError(null);
    try {
      setValidation(
        await validateSnippet(
          { source_language: sourceLang, target_language: targetLang, content: sourceCode, cases },
          controller.signal
        )
      );
    } catch (err) {
      setValidationError(
        controller.signal.aborted ? 'Validation arrêtée : aucun résultat.' : err instanceof Error ? err.message : 'Validation impossible.'
      );
    } finally {
      setValidationRun(null);
    }
  };

  const handleValidateIr = async () => {
    setBusy('ir');
    try {
      const res = await validateIrDocument(irText);
      setIrResult(res);
    } finally {
      setBusy(null);
    }
  };

  // Monaco has no MATLAB mode: plain text rather than a wrong colouring.
  const monacoSourceLang = sourceLang === 'matlab' ? 'plaintext' : ['typescript', 'javascript', 'c', 'cpp', 'ruby', 'perl', 'java', 'php', 'r', 'csharp'].includes(sourceLang) ? sourceLang : 'python';
  const monacoTargetLang = ['typescript', 'javascript', 'java', 'cpp', 'rust', 'kotlin'].includes(targetLang) ? targetLang : 'python';

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            Espace de traduction
          </h1>
          <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
            Moteur déterministe Python ↔ IR v0.3.0 ↔ TypeScript, Python → JavaScript, Python → Java, Python → C++, Python → Rust, JavaScript → TypeScript, C → Rust, C++ → Rust, Ruby → Python, Perl → Python, Java → Kotlin, Java → Python, PHP → Python, R → Python, MATLAB → Python, C# → Java et C# → Python (sans IA), avec validation cible réelle.
          </p>
        </div>
        <div
          role="tablist"
          aria-label="Mode de l’espace"
          className="inline-flex items-center gap-1 rounded-lg bg-slate-200/70 dark:bg-slate-800 p-1"
        >
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'workspace'}
            onClick={() => setTab('workspace')}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
              tab === 'workspace'
                ? 'bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Traducteur
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === 'ir'}
            onClick={() => setTab('ir')}
            className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
              tab === 'ir'
                ? 'bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100'
                : 'text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200'
            }`}
          >
            Validateur IR v0.3.0
          </button>
        </div>
      </div>

      {tab === 'workspace' ? (
        <div className="space-y-5">
          <div className="flex flex-wrap items-end gap-3 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
              Source
              <select
                value={sourceLang}
                onChange={(e) => handleSourceLangChange(e.target.value)}
                className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              >
                <option value="python">Python (sous-ensemble)</option>
                <option value="typescript">TypeScript (sous-ensemble)</option>
                <option value="javascript">JavaScript (sous-ensemble)</option>
                <option value="c">C (sous-ensemble)</option>
                <option value="cpp">C++ (sous-ensemble)</option>
                <option value="ruby">Ruby (sous-ensemble)</option>
                <option value="perl">Perl 5 (sous-ensemble)</option>
                <option value="java">Java 21 (sous-ensemble)</option>
                <option value="php">PHP 8 (sous-ensemble)</option>
                <option value="r">R 4.5 (sous-ensemble)</option>
                <option value="matlab">MATLAB (sous-ensemble, comme Octave 9)</option>
                <option value="csharp">C# 12 (sous-ensemble, comme .NET 10)</option>
                <option value="demo-exp">demo-exp (indisponible)</option>
              </select>
            </label>

            <button
              type="button"
              onClick={handleSwapDirection}
              disabled={!canSwap}
              title={canSwap ? 'Inverser la direction' : 'Cette direction n’a pas encore de sens inverse'}
              aria-label="Inverser la direction de traduction"
              className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 p-2.5 text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors disabled:cursor-not-allowed disabled:opacity-50"
            >
              <ArrowLeftRight className="h-4 w-4" aria-hidden="true" />
            </button>

            <label className="flex flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
              Cible
              <select
                value={targetLang}
                onChange={(e) => {
                  setTargetLang(e.target.value);
                  setOutcome(null);
                }}
                className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 text-sm text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              >
                <option value="typescript" disabled={['c', 'cpp', 'ruby', 'perl', 'java', 'php', 'r', 'matlab', 'csharp'].includes(sourceLang)}>TypeScript (sous-ensemble)</option>
                <option value="javascript" disabled={sourceLang !== 'python'}>JavaScript (depuis Python)</option>
                <option value="java" disabled={!['python', 'csharp'].includes(sourceLang)}>Java (depuis Python ou C#)</option>
                <option value="cpp" disabled={sourceLang !== 'python'}>C++ (depuis Python)</option>
                <option value="rust" disabled={!['c', 'cpp', 'python'].includes(sourceLang)}>Rust (depuis C, C++ ou Python)</option>
                <option value="python" disabled={['javascript', 'c', 'cpp'].includes(sourceLang)}>Python (depuis TypeScript, Ruby, Perl, PHP, R, MATLAB, Java ou C#)</option>
                <option value="kotlin" disabled={sourceLang !== 'java'}>Kotlin (depuis Java)</option>
                <option value="demo-exp">demo-exp (indisponible)</option>
              </select>
            </label>

            <label className="flex min-w-[180px] flex-1 flex-col gap-1 text-xs font-medium text-slate-600 dark:text-slate-400">
              Chemin relatif
              <input
                type="text"
                value={filePath}
                onChange={(e) => setFilePath(e.target.value)}
                className="rounded-md border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3 py-2 font-mono text-xs text-slate-900 dark:text-slate-100 focus:outline-none focus:ring-2 focus:ring-blue-600"
              />
            </label>

            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => void handleAnalyze()}
                className="inline-flex items-center gap-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 px-3.5 py-2 text-sm font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0"
              >
                <FileCode2 className="h-4 w-4" aria-hidden="true" />
                {busy === 'analyze' ? 'Analyse...' : 'Analyser IR'}
              </button>
              <button
                type="button"
                disabled={busy !== null}
                onClick={() => void handleTranslate()}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0"
              >
                <Play className="h-4 w-4" aria-hidden="true" />
                {busy === 'preview' ? 'Traduction...' : 'Traduire'}
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
            <span>Exemples :</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('python');
                setTargetLang('typescript');
                setFilePath('examples/math_utils.py');
                setSourceCode(PYTHON_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Python → TypeScript
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('typescript');
                setTargetLang('python');
                setFilePath('examples/math_utils.ts');
                setSourceCode(TS_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              TypeScript → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('python');
                setTargetLang('javascript');
                setFilePath('examples/math_utils.py');
                setSourceCode(PYTHON_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Python → JavaScript
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('python');
                setTargetLang('java');
                setFilePath('examples/math_utils.py');
                setSourceCode(PYTHON_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Python → Java
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('python');
                setTargetLang('cpp');
                setFilePath('examples/math_utils.py');
                setSourceCode(PYTHON_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Python → C++
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('python');
                setTargetLang('rust');
                setFilePath('examples/notes.py');
                setSourceCode(PYTHON_RUST_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Python → Rust
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('javascript');
                setTargetLang('typescript');
                setFilePath('examples/stats.js');
                setSourceCode(JS_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              JavaScript → TypeScript
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('c');
                setTargetLang('rust');
                setFilePath('examples/stats.c');
                setSourceCode(C_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              C → Rust
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('cpp');
                setTargetLang('rust');
                setFilePath('examples/account.cpp');
                setSourceCode(CPP_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              C++ → Rust
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('ruby');
                setTargetLang('python');
                setFilePath('examples/notes.rb');
                setSourceCode(RUBY_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Ruby → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('perl');
                setTargetLang('python');
                setFilePath('examples/notes.pl');
                setSourceCode(PERL_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Perl → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('php');
                setTargetLang('python');
                setFilePath('examples/notes.php');
                setSourceCode(PHP_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              PHP → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('r');
                setTargetLang('python');
                setFilePath('examples/notes.R');
                setSourceCode(R_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              R → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('matlab');
                setTargetLang('python');
                setFilePath('examples/notes.m');
                setSourceCode(MATLAB_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              MATLAB → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('java');
                setTargetLang('kotlin');
                setFilePath('examples/Notes.java');
                setSourceCode(JAVA_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Java → Kotlin
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('java');
                setTargetLang('python');
                setFilePath('examples/Notes.java');
                setSourceCode(JAVA_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Java → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('csharp');
                setTargetLang('java');
                setFilePath('examples/Notes.cs');
                setSourceCode(CSHARP_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              C# → Java
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('csharp');
                setTargetLang('python');
                setFilePath('examples/Notes.cs');
                setSourceCode(CSHARP_SAMPLE);
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              C# → Python
            </button>
            <span aria-hidden="true">·</span>
            <button
              type="button"
              onClick={() => {
                setSourceLang('python');
                setTargetLang('typescript');
                setFilePath('examples/unsupported.py');
                setSourceCode('class Service:\n    async def run(self):\n        return 42\n');
                setOutcome(null);
              }}
              className="hover:text-blue-600 dark:hover:text-blue-400 underline underline-offset-2"
            >
              Cas non pris en charge (bloqué)
            </button>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-2.5 text-xs text-slate-600 dark:text-slate-400">
                <span className="font-medium text-slate-900 dark:text-slate-100">Code source</span>
                <span className="font-mono">{filePath}</span>
              </div>
              <CodeSurface
                ariaLabel="Éditeur de code source"
                value={sourceCode}
                onChange={setSourceCode}
                language={monacoSourceLang}
                isDark={isDark}
                height="360px"
              />
            </div>

            <div className="flex flex-col overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
              <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 px-4 py-2 text-xs text-slate-600 dark:text-slate-400">
                <span className="font-medium text-slate-900 dark:text-slate-100">
                  Code cible ({targetLang})
                </span>
                <div className="flex items-center gap-2">
                  {outcome?.validation && (
                    <span
                      title={outcome.validation.message}
                      className={`font-mono ${
                        outcome.validation.syntax_valid === null
                          ? 'text-amber-700 dark:text-amber-400'
                          : outcome.validation.syntax_valid
                            ? 'text-emerald-700 dark:text-emerald-400'
                            : 'text-red-700 dark:text-red-400'
                      }`}
                    >
                      {outcome.validation.syntax_valid === null
                        ? 'compilation : non vérifiée'
                        : outcome.validation.syntax_valid
                          ? `compilation : ok${outcome.validation.metadata?.isolation === 'none' ? ' (hors sandbox)' : ''}`
                          : 'compilation : échec'}
                    </span>
                  )}
                  {outcome?.translated_code && (
                    <button
                      type="button"
                      onClick={() => void handleCopyOutput()}
                      className="inline-flex items-center gap-1 rounded border border-slate-300 dark:border-slate-700 px-2 py-0.5 text-[11px] text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800"
                    >
                      {copied ? (
                        <>
                          <Check className="h-3 w-3" aria-hidden="true" />
                          Copié
                        </>
                      ) : (
                        <>
                          <Copy className="h-3 w-3" aria-hidden="true" />
                          Copier
                        </>
                      )}
                    </button>
                  )}
                </div>
              </div>
              {outcome?.translated_code ? (
                <CodeSurface
                  ariaLabel="Code cible généré"
                  value={outcome.translated_code}
                  language={monacoTargetLang}
                  isDark={isDark}
                  readOnly
                  height="360px"
                />
              ) : (
                <div className="flex flex-1 min-h-[360px] flex-col items-center justify-center p-8 text-center">
                  <ShieldAlert className="h-6 w-6 text-slate-400 dark:text-slate-500 mb-3" aria-hidden="true" />
                  <p className="text-sm font-medium text-slate-800 dark:text-slate-200">
                    {outcome?.blocked
                      ? 'Traduction bloquée par sécurité'
                      : 'En attente de traduction'}
                  </p>
                  <p className="mt-1 max-w-sm text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                    {outcome?.blocked
                      ? 'Des constructions hors du sous-ensemble pris en charge, ou des erreurs de syntaxe, ont été détectées. Aucune approximation n’a été générée. Le détail est dans les diagnostics.'
                      : 'Cliquez sur « Traduire » pour exécuter le pipeline source → IR → cible.'}
                  </p>
                </div>
              )}
            </div>
          </div>

          {requestError && (
            <NoticeBanner tone="unavailable" title="Requête refusée par l’API">
              {requestError}
            </NoticeBanner>
          )}

          {outcome && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-semibold text-slate-900 dark:text-slate-100">
                  {outcome.message}
                </span>
                <span className="font-mono text-slate-500 dark:text-slate-400">
                  statut : {outcome.status}
                  {outcome.parser_backend ? ` · ${outcome.parser_backend}` : ''}
                  {outcome.ai_used === false ? ' · IA : non' : ''}
                </span>
              </div>

              {outcome.validation && (outcome.validation.syntax_valid !== true || outcome.validation.metadata?.isolation === 'none') && (
                <p
                  className={`text-xs ${
                    outcome.validation.syntax_valid === false
                      ? 'text-red-700 dark:text-red-400'
                      : 'text-amber-700 dark:text-amber-400'
                  }`}
                >
                  {outcome.validation.message}
                </p>
              )}

              {outcome.diagnostics.length > 0 && (
                <ul className="space-y-1.5 border-t border-slate-100 dark:border-slate-800 pt-3 font-mono text-xs">
                  {outcome.diagnostics.map((d, idx) => (
                    <li
                      key={`${d.code}-${idx}`}
                      className={
                        d.severity === 'error' || d.severity === 'fatal'
                          ? 'text-red-700 dark:text-red-400'
                          : d.severity === 'warning'
                            ? 'text-amber-700 dark:text-amber-400'
                            : 'text-slate-600 dark:text-slate-400'
                      }
                    >
                      [{d.severity}] {d.code}
                      {d.location ? ` (L${d.location.start.line}:${d.location.start.column})` : ''} :{' '}
                      {d.message}
                    </li>
                  ))}
                </ul>
              )}

              {outcome.ir_module && (
                <div className="border-t border-slate-100 dark:border-slate-800 pt-3">
                  <button
                    type="button"
                    onClick={() => setShowIrJson((prev) => !prev)}
                    className="text-xs font-medium text-blue-600 dark:text-blue-400 hover:underline"
                  >
                    {showIrJson ? 'Masquer l’IR v0.3.0 générée' : 'Afficher l’IR v0.3.0 générée'}
                  </button>
                  {showIrJson && (
                    <pre className="mt-2 max-h-64 overflow-auto rounded-md border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-3 font-mono text-[11px] leading-5 text-slate-800 dark:text-slate-200">
                      {JSON.stringify(outcome.ir_module, null, 2)}
                    </pre>
                  )}
                </div>
              )}
            </div>
          )}

          {outcome?.status === 'completed' && outcome.translated_code && sandbox && (
            <section className="space-y-4 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-slate-100">Comparer les comportements</h2>
              {!sandbox.available && (
                <NoticeBanner tone="unavailable" title="Exécution refusée : aucune sandbox sécurisée sur cette machine">
                  {sandbox.backends[0]?.reason}
                </NoticeBanner>
              )}
              <ValidationLauncher
                available={sandbox.available}
                running={validationRun !== null}
                step="Exécution dans la sandbox…"
                example='[{"function": "hypotenuse", "args": [3, 4]}]'
                onStart={(cases) => void handleValidation(cases)}
                onCancel={() => validationRun?.abort()}
              />
              {validationError && (
                <NoticeBanner tone="unavailable" title="Validation non effectuée">{validationError}</NoticeBanner>
              )}
              {validation?.report && <ValidationReport report={validation.report} markdown={validation.markdown} />}
            </section>
          )}
        </div>
      ) : (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-slate-600 dark:text-slate-400">
              Les documents IR v0.1.0 et v0.2.0 sont automatiquement migrés vers v0.3.0 avant validation par le moteur Python.
            </p>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => void fetchExampleIr().then((j) => setIrText(j))}
                className="rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 whitespace-nowrap shrink-0"
              >
                Recharger l’exemple
              </button>
              <button
                type="button"
                disabled={busy === 'ir'}
                onClick={() => void handleValidateIr()}
                className="inline-flex items-center gap-2 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50 whitespace-nowrap shrink-0"
              >
                <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                {busy === 'ir' ? 'Validation...' : 'Valider l’IR'}
              </button>
            </div>
          </div>

          <div className="overflow-hidden rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
            <CodeSurface
              ariaLabel="Éditeur JSON IR"
              value={irText}
              onChange={setIrText}
              language="json"
              isDark={isDark}
              height="380px"
            />
          </div>

          {irResult && (
            <div className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span
                  className={`font-semibold ${
                    irResult.valid
                      ? 'text-emerald-700 dark:text-emerald-400'
                      : 'text-red-700 dark:text-red-400'
                  }`}
                >
                  {irResult.valid
                    ? `Document IR v${irResult.schema_version} valide`
                    : 'Document IR invalide'}
                </span>
                <span className="font-mono text-xs text-slate-500 dark:text-slate-400 tabular-nums">
                  {irResult.summary.functions} fn · {irResult.summary.classes} classes ·{' '}
                  {irResult.summary.imports} imports · {irResult.summary.dependencies} deps
                </span>
              </div>
              {irResult.diagnostics.length === 0 ? (
                <p className="text-xs text-slate-600 dark:text-slate-400">
                  Aucun diagnostic émis. Identifiants uniques, références cohérentes et version
                  de schéma vérifiés.
                </p>
              ) : (
                <ul className="space-y-1.5 font-mono text-xs">
                  {irResult.diagnostics.map((d, idx) => (
                    <li
                      key={`${d.code}-${idx}`}
                      className={
                        d.severity === 'error' || d.severity === 'fatal'
                          ? 'text-red-700 dark:text-red-400'
                          : 'text-amber-700 dark:text-amber-400'
                      }
                    >
                      [{d.severity}] {d.code} : {d.message}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
