/**
 * Example programs of the translation space, one per source language (and one for Python → Rust,
 * whose subset differs). They only fill the editor: what can be translated is decided by the engine.
 */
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

export interface Sample {
  path: string;
  code: string;
}

const BY_SOURCE: Record<string, Sample> = {
  python: { path: 'examples/math_utils.py', code: PYTHON_SAMPLE },
  typescript: { path: 'examples/math_utils.ts', code: TS_SAMPLE },
  javascript: { path: 'examples/stats.js', code: JS_SAMPLE },
  c: { path: 'examples/stats.c', code: C_SAMPLE },
  cpp: { path: 'examples/account.cpp', code: CPP_SAMPLE },
  ruby: { path: 'examples/notes.rb', code: RUBY_SAMPLE },
  perl: { path: 'examples/notes.pl', code: PERL_SAMPLE },
  java: { path: 'examples/Notes.java', code: JAVA_SAMPLE },
  php: { path: 'examples/notes.php', code: PHP_SAMPLE },
  r: { path: 'examples/notes.R', code: R_SAMPLE },
  matlab: { path: 'examples/notes.m', code: MATLAB_SAMPLE },
  csharp: { path: 'examples/Notes.cs', code: CSHARP_SAMPLE },
};

const BY_DIRECTION: Record<string, Sample> = {
  'python->rust': { path: 'examples/notes.py', code: PYTHON_RUST_SAMPLE },
};

/** The example for a direction, or null when the source language has none. */
export function sampleFor(source: string, target: string): Sample | null {
  return BY_DIRECTION[`${source}->${target}`] ?? BY_SOURCE[source] ?? null;
}

/** A program outside every subset: the engine blocks it and explains why. */
export const BLOCKED_SAMPLE: Sample = {
  path: 'examples/unsupported.py',
  code: 'class Service:\n    async def run(self):\n        return 42\n',
};

/** File name for a pasted program, from the extensions the engine declares. */
export function defaultPath(source: string, extensions: string[] = []): string {
  const sample = BY_SOURCE[source];
  if (sample) return sample.path;
  return `examples/sample${extensions[0] ?? '.txt'}`;
}
