"""Phase 5: Perl -> Python. Perl's rules (numbers that are strings, undef, integer and floating-point arithmetic, display,
die messages, captures) are kept by the _pl_ helpers; the `perl` of the machine checks them, the sandbox compares both programs."""

from __future__ import annotations

import ast
import json
import math
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from typing import Any

from engine.conformance import suite
from engine.conformance.compare import compare_calls, compare_runs
from engine.core import TranslationEngine
from engine.project.elements import split_elements
from engine.project.graph import ModuleResolver
from engine.project.naming import plan_layout
from engine.project.service import ProjectService
from engine.translation import TranslationRequest
from languages.perl.frontend import outline_perl, parse_perl_project, parse_perl_to_ir
from languages.perl.names import python_function_name
from languages.perl.regex import RegexRefused, convert
from languages.python import plrt
from languages.python.from_perl import _RUNTIME
from languages.python.from_ruby import runtime_code
from languages.registry import create_default_registry
from sandbox import select_runner

PERL = shutil.which("perl")

SAMPLE = '''\
#!/usr/bin/perl
# Notes d'une classe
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
    print join(" ", diviser(7, 2), diviser(-7, 2), max(@notes), 10 / 3, 1e21, "3 pommes" + 2), "\\n";
    print diviser(1, 0);
    (my $nom = "  Perl  ") =~ s/^\\s+|\\s+$//g;
    print "[$nom] ", length("été"), "\\n";
}

main() unless caller;
'''

_ENGINE = TranslationEngine(create_default_registry())


def translate(code: str, path: str = "m.pl") -> Any:
    return _ENGINE.preview_translation(TranslationRequest("perl", "python", path, code))


def python(code: str) -> str:
    result = translate(code)
    assert result.translated_code is not None, [d.message for d in result.diagnostics]
    return str(result.translated_code)


def codes(code: str) -> set[str]:
    return {d.code for d in parse_perl_to_ir("m.pl", code).diagnostics}


def user_code(code: str) -> str:
    """The translated module without the helpers it carries."""
    return code.split("# --- Sémantique de Perl")[0]


def run_perl(script: str, stdin: str = "") -> str:
    """The output of a Perl script, one character per byte (Perl writes the bytes of its strings)."""
    assert PERL is not None
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "t.pl"
        path.write_text(script, encoding="utf-8")
        done = subprocess.run([PERL, str(path)], input=stdin.encode(), capture_output=True, check=True, timeout=120)
    return done.stdout.decode("latin-1")


class SingleFileTests(unittest.TestCase):
    def test_the_sample_translates_into_readable_python(self) -> None:
        result = translate(SAMPLE)
        self.assertEqual(result.status, "completed", [d.message for d in result.diagnostics])
        code = result.translated_code or ""
        ast.parse(code)
        mine = user_code(code)
        self.assertIn("def moyenne(*notes):", mine)
        self.assertIn("def mention(note=None):", mine)
        self.assertIn("SEUIL = 10", code)
        self.assertIn('if __name__ == "__main__":', code)
        self.assertIn("except _PlDie as _pl_error:", mine)
        self.assertIn("for n in notes:", mine)
        # Only the helpers that the module uses are copied, after the user's code.
        self.assertNotIn("def _pl_splice(", code)
        self.assertIn("def _pl_div(a, b, file, line):", code)

    @unittest.skipUnless(PERL, "perl absent")
    def test_perl_and_python_print_the_same_thing(self) -> None:
        code = python(SAMPLE)
        assert PERL is not None
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "m.pl").write_text(SAMPLE, encoding="utf-8")
            (root / "m.py").write_text(code, encoding="utf-8")
            expected = subprocess.run([PERL, "m.pl"], cwd=root, capture_output=True, check=True)
            observed = subprocess.run([sys.executable, "m.py"], cwd=root, capture_output=True, check=True)
        self.assertEqual(observed.stdout, expected.stdout)
        text = observed.stdout.decode("utf-8")
        self.assertIn("3/4 admis, moyenne 11.75", text)
        self.assertIn("3.5 -3.5 17 3.33333333333333 1e+21 5", text)
        self.assertIn("erreur : Illegal division by zero at m.pl line 30.", text)
        self.assertIn("[Perl] 5", text)  # without use utf8, "été" is 5 bytes for Perl, and for the translation
        # use warnings: Perl warns on "3 pommes" + 2, the translation does not (a documented limit).
        self.assertIn(b"isn't numeric", expected.stderr)
        self.assertEqual(observed.stderr, b"")

    def test_known_types_let_the_translation_use_python_directly(self) -> None:
        mine = user_code(python("sub f {\n    my $t = 0;\n    for my $i (1 .. 5) { $t += $i * 2 }\n    return $t;\n}\n"))
        self.assertIn("for i in range(1, 6):", mine)
        # Even between integers, Perl's * and + become floating-point past 2**63: the helpers stay.
        self.assertIn("t = _pl_add(t, _pl_mul(i, 2))", mine)
        mine = user_code(python("sub f {\n    my @t = sort { $a <=> $b } (3, 1);\n    return join(',', @t);\n}\n"))
        self.assertIn("t = _pl_sort([3, 1], lambda a, b: _pl_ncmp(a, b))", mine)
        self.assertIn('return _pl_join(",", t)', mine)

    def test_perl_truthiness_and_undef_are_kept(self) -> None:
        mine = user_code(python("sub f {\n    my $x = shift;\n    return $x ? 1 : 2;\n}\n"))
        self.assertIn("1 if _pl_t(x) else 2", mine)  # "0" and "0.0"... are not Python's falsy values
        mine = user_code(python("sub f {\n    my ($a1, $b1) = @_;\n    return $a1 // $b1;\n}\n"))
        self.assertIn("_pl_dor(a1, lambda: b1)", mine)

    def test_what_python_cannot_express_is_refused(self) -> None:
        self.assertIn("HASH_UNSUPPORTED", codes("my %h = (a => 1);\n"))
        self.assertIn("REFERENCE_UNSUPPORTED", codes("my @t = (1);\nmy $r = \\@t;\n"))
        self.assertIn("CLASS_UNSUPPORTED", codes("package P;\nsub new { return bless {}, shift; }\n1;\n"))
        self.assertIn("LOCAL_UNSUPPORTED", codes("sub f { local $_ = 1; }\n"))
        self.assertIn("UNDEFINED_VARIABLE", codes("sub f { $x = 1; }\n"))
        self.assertIn("CONTEXT_UNSUPPORTED", codes("sub p { return (1, 2); }\nsub f { my $n = p(); return $n; }\n"))
        self.assertIn("CONTEXT_UNSUPPORTED", codes("sub p { return; }\nsub f { my @t = (p(), 1); return 1; }\n"))
        self.assertIn("ALIAS_UNSUPPORTED", codes("sub f { my @t = (1); for my $v (@t) { $v = 2 } }\n"))
        self.assertIn("INCDEC_IN_EXPRESSION", codes("sub f { my $i = 0; my $j = $i++; }\n"))
        self.assertIn("REGEX_UNSUPPORTED", codes("sub f { my ($s, $m) = @_; return $s =~ /$m/; }\n"))
        self.assertIn("ARITY_MISMATCH", codes("use v5.36;\nsub g ($a1) { return $a1; }\nsub f { return g(1, 2); }\n"))
        self.assertIn("IMPORT_UNRESOLVED", codes("use Mon::Module;\n"))
        self.assertIn("NON_ASCII_STRING", codes('use utf8;\nsub f { return "é"; }\n'))

    def test_regular_expressions_are_converted_or_refused(self) -> None:
        self.assertEqual(convert(r"^\s+(\w+)\z", "", "")[0], r"^\s+(\w+)\Z")
        self.assertEqual(convert(r"(?<an>\d{4})-\g{1}", "", "")[0], r"(?P<an>\d{4})-(?:\1)")
        self.assertEqual(convert(r"[[:alpha:]]+", "i", "")[0], r"[a-zA-Z]+")
        for pattern in (r"\p{L}", r"\G", r"(?{ 1 })", r"\Qa.b\E"):
            with self.assertRaises(RegexRefused):
                convert(pattern, "", "")

    def test_names_follow_python(self) -> None:
        self.assertEqual(python_function_name("len"), "len_")
        self.assertEqual(python_function_name("lambda"), "lambda_")
        self.assertEqual(python_function_name("_pl_s"), "_pl_s_")
        self.assertEqual(python_function_name("moyenne"), "moyenne")
        mine = user_code(python("sub len { my $x = shift; return length($x); }\nsub f { return len('ab'); }\n"))
        self.assertIn("def len_(x=None):", mine)
        self.assertIn('return len_("ab")', mine)

    def test_only_perl_to_python_is_offered(self) -> None:
        matrix = {(e["source"], e["target"]): e["status"] for e in create_default_registry().compatibility_matrix().to_list()}
        self.assertNotEqual(matrix[("perl", "python")], "unavailable")
        self.assertEqual(matrix[("perl", "typescript")], "unavailable")
        self.assertEqual(matrix[("python", "perl")], "unavailable")


@unittest.skipUnless(PERL, "perl absent")
class RuntimeTests(unittest.TestCase):
    """The helpers of plrt.py against the perl of the machine: same values, same displays, same die messages."""

    VALUES: list[tuple[str, Any]] = [
        ("0", 0), ("1", 1), ("-7", -7), ("3", 3), ("2.5", 2.5), ("-0.5", -0.5), ("1e20", 1e20), ("9223372036854775807", 9223372036854775807),
        ("-9223372036854775808", -9223372036854775808), ("18446744073709551615", 18446744073709551615), ('"10"', "10"), ('"3.5"', "3.5"),
        ('"abc"', "abc"), ('""', ""), ('" 12abc"', " 12abc"), ('"0x1A"', "0x1A"), ('"1e3"', "1e3"), ('"-0"', "-0"), ("undef", None),
        ('"inf"', "inf"), ('"nan"', "nan"),
    ]
    OPERATORS = {"+": "_pl_add", "-": "_pl_sub", "*": "_pl_mul", "/": "_pl_div", "%": "_pl_mod", "**": "_pl_pow", ".": "_pl_cat",
                 "x": "_pl_repeat", "==": "_pl_num_eq", "<": "_pl_lt", "<=>": "_pl_ncmp", "eq": "_pl_str_eq", "cmp": "_pl_scmp"}
    LOCATED = {"_pl_div", "_pl_mod"}  # their die message names the file and the line

    @staticmethod
    def observe(function: Any, *args: Any) -> str:
        try:
            value = function(*args)
        except plrt._PlDie as exc:
            return "ERR " + str(plrt._pl_s(exc.value)).split(" at ")[0]
        return "[undef]" if value is None else f"[{plrt._pl_s(value)}]"

    PERL_OBSERVE = (
        "no warnings;\n"
        "sub run { my $v = eval { $_[0]->() }; if ($@) { (my $m = $@) =~ s/ at .*//s; print \"ERR $m\\n\" } "
        "else { print defined $v ? \"[$v]\\n\" : \"[undef]\\n\" } }\n"
    )

    def test_operators_behave_as_in_perl(self) -> None:
        lines, expected = [], []
        for op, helper in self.OPERATORS.items():
            function = getattr(plrt, helper)
            for left, a in self.VALUES:
                for right, b in self.VALUES:
                    if op == "x" and isinstance(b, int) and b > 100 or op == "x" and isinstance(b, float) and b > 100:
                        continue  # a repetition of millions of characters: nothing to learn
                    lines.append(f"run(sub {{ my $l = {left}; my $r = {right}; $l {op} $r }});")
                    extra = ("-e", 1) if helper in self.LOCATED else ()
                    expected.append(self.observe(function, a, b, *extra))
        observed = run_perl(self.PERL_OBSERVE + "\n".join(lines)).splitlines()
        self.assertEqual(len(observed), len(expected))
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches, [])

    def test_functions_behave_as_in_perl(self) -> None:
        functions = {"length": "_pl_length", "uc": "_pl_uc", "lc": "_pl_lc", "ucfirst": "_pl_ucfirst", "int": "_pl_int",
                     "abs": "_pl_abs", "-": "_pl_neg", "!": "_pl_not", "defined": None, "hex": "_pl_hex", "oct": "_pl_oct",
                     "sqrt": "_pl_sqrt", "ord": "_pl_ord", "chr": "_pl_chr", "reverse": "_pl_reverse_str", "quotemeta": "_pl_quotemeta"}
        values = [*self.VALUES, ('"Été"', plrt._pl_b("Été")), ("-2.5", -2.5), ('"a-b.c"', "a-b.c"), ("65", 65), ('"0 but true"', "0 but true")]
        lines, expected = [], []
        for name, helper in functions.items():
            if helper is None:
                continue
            function = getattr(plrt, helper)
            for literal, value in values:
                if name in ("chr",) and not (isinstance(value, int) and 0 <= value < 256):
                    continue  # chr of a wide character: Perl writes UTF-8 with a warning, nothing to compare here
                call = f"{name} $v" if name in ("-", "!") else f"scalar {name}($v)" if name == "reverse" else f"{name}($v)"
                lines.append(f"run(sub {{ my $v = {literal}; {call} }});")
                extra = ("-e", 1) if helper == "_pl_sqrt" else ()
                expected.append(self.observe(function, value, *extra))
        observed = run_perl(self.PERL_OBSERVE + "\n".join(lines)).splitlines()
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches, [])

    def test_sprintf_and_string_functions_behave_as_in_perl(self) -> None:
        formats = ["%d", "%5d", "%-5d|", "%05d", "%+d", "%x", "%X", "%o", "%b", "%e", "%.3e", "%g", "%.10g", "%f", "%.2f", "%8.3f",
                   "%s", "%5s", "%-5s|", "%.2s", "%%", "%c", "%u", "%#x", "%#o", "%.0f", "% d"]
        values = [("0", 0), ("42", 42), ("-42", -42), ("3.14159", 3.14159), ("2.5", 2.5), ("-0.5", -0.5), ("1e20", 1e20), ('"12abc"', "12abc"),
                  ('"abc"', "abc"), ("undef", None), ("1e-5", 1e-5), ("9223372036854775807", 9223372036854775807), ("0.125", 0.125)]
        lines, expected = [], []
        for fmt in formats:
            for literal, value in values:
                if fmt == "%c" and not (isinstance(value, int) and 0 <= value < 256):
                    continue
                lines.append(f"run(sub {{ my $v = {literal}; sprintf('{fmt}', $v) }});")
                expected.append(self.observe(plrt._pl_sprintf, fmt, value))
        for text, pattern, limit in (("a,b,,c,,", ",", 0), ("a,b,,c,,", ",", -1), (" un  deux ", " ", 0), ("abc", "", 0),
                                     ("a1b2c3", r"\d", 2), ("a-b", "(-)", 0), ("", ",", 0)):
            if pattern == " ":
                lines.append(f"run(sub {{ join '|', split(' ', '{text}') }});")
                expected.append(self.observe(lambda t: plrt._pl_join("|", plrt._pl_split(None, t)), text))
                continue
            lines.append(f"run(sub {{ join '|', split(/{pattern}/, '{text}', {limit}) }});")
            compiled = plrt._pl_re.compile(pattern, plrt._pl_re.ASCII)
            expected.append(self.observe(lambda t, c=compiled, n=limit: plrt._pl_join("|", plrt._pl_split(c, t, n)), text))
        for text in ("aa", "Az", "zz", "a9", "Zz", "zZ9", "9", "", "a-b", "3.5", "0x1"):
            lines.append(f"run(sub {{ my $v = '{text}'; $v++; $v }});")
            expected.append(self.observe(plrt._pl_incr, text))
        observed = run_perl(self.PERL_OBSERVE + "\n".join(lines)).splitlines()
        mismatches = [(line, o, e) for line, o, e in zip(lines, observed, expected, strict=True) if o != e]
        self.assertEqual(mismatches, [])

    def test_numbers_are_shown_as_perl_shows_them(self) -> None:
        generator = random.Random(20261224)
        floats = [generator.uniform(-1, 1) * 10.0 ** generator.randint(-30, 30) for _ in range(400)]
        floats += [0.1, 1e15, 1e16, 1e21, 9007199254740993.0, -0.0, 1.5e-7, 123456789012345678.0, math.inf, -math.inf]
        hexes = "\n".join(struct.pack(">d", f).hex() for f in floats)
        # The value is shown before any arithmetic: perl keeps the integer of an integral float that an operator read, and
        # shows 1e15 as 1000000000000000 afterwards (a documented limit of the translation).
        script = "while (my $l = <STDIN>) { chomp $l; my $f = unpack('d>', pack('H*', $l)); my $s = \"$f\"; print $s, ' ', $f * 1, \"\\n\" }"
        observed = run_perl(script, hexes).splitlines()
        expected = [f"{plrt._pl_s(f)} {plrt._pl_s(plrt._pl_mul(f, 1))}" for f in floats]
        self.assertEqual([(f, o, e) for f, o, e in zip(floats, observed, expected, strict=True) if o != e], [])

    def test_each_helper_comes_with_what_it_uses(self) -> None:
        code = runtime_code({"_pl_print"}, _RUNTIME)
        namespace: dict[str, Any] = {}
        exec(compile(code, "<runtime>", "exec"), namespace)  # noqa: S102 - the file of this repository
        self.assertIn("_pl_s", namespace)
        self.assertNotIn("_pl_sort", namespace)

    def test_the_die_class_is_shared_by_every_module(self) -> None:
        first: dict[str, Any] = {}
        second: dict[str, Any] = {}
        code = runtime_code({"_pl_die", "_PlDie"}, _RUNTIME)
        exec(compile(code, "<a>", "exec"), first)  # noqa: S102
        exec(compile(code, "<b>", "exec"), second)  # noqa: S102
        self.assertIs(first["_PlDie"], second["_PlDie"])
        with self.assertRaises(second["_PlDie"]):
            first["_pl_die"](["non\n"], "m.pl", 1)


class HarnessTests(unittest.TestCase):
    def test_perl_numbers_are_compared_by_value(self) -> None:
        five = {"stdout": "", "args_after": [], "value": {"t": "int", "v": "0x5"}}
        five_float = {"stdout": "", "args_after": [], "value": {"t": "float", "v": "5", "integral": True}}
        # Perl does not say whether 5 is an integer or a float: the same value, under a named rule.
        outcome = compare_calls(five_float, five, strict="perl")
        self.assertEqual((outcome["outcome"], outcome["rules"]), ("normalized", ["PERL_NUMBER"]))
        self.assertEqual(compare_calls(five_float, five, strict=True)["differences"], ["value"])
        six = {**five, "value": {"t": "int", "v": "0x6"}}
        self.assertEqual(compare_calls(five_float, six, strict="perl")["differences"], ["value"])

    def test_the_exit_status_of_an_uncaught_die_is_normalized(self) -> None:
        # perl exits with $! (2 after use lib…) or 255: the translation always gives 255, with the same message.
        run = {"status": "completed", "exit_code": 2, "stdout": "a\n", "stderr": "Non at m.pl line 3.\n", "file_changes": {}}
        other = {**run, "exit_code": 255}
        outcome = compare_runs(run, other, strict="perl")
        self.assertEqual((outcome["outcome"], outcome["rules"]), ("normalized", ["DIE_EXIT_STATUS"]))
        self.assertEqual(compare_runs(run, {**other, "stderr": "Autre\n"}, strict="perl")["outcome"], "different")
        self.assertEqual(compare_runs(run, {**other, "exit_code": 1}, strict="perl")["outcome"], "different")


class ProjectTests(unittest.TestCase):
    FILES = {
        "lib/Calcul/Base.pm": 'package Calcul::Base;\nuse strict;\nuse warnings;\n\nsub verifier {\n    my $n = shift;\n'
                              '    die "négatif : $n\\n" if $n < 0;\n    return $n;\n}\n\n1;\n',
        "lib/Outils.pm": "package Outils;\nuse strict;\nuse warnings;\nuse Exporter 'import';\nuse Calcul::Base;\n"
                         "our @EXPORT_OK = qw(carre);\n\nsub carre {\n    my $n = shift;\n    return Calcul::Base::verifier($n) ** 2;\n}\n\n1;\n",
        "main.pl": "use strict;\nuse warnings;\nuse lib 'lib';\nuse Outils qw(carre);\nuse Calcul::Base;\n\nsub calcul {\n"
                   "    my $n = shift;\n    my $r = eval { carre($n) + Calcul::Base::verifier($n) };\n"
                   '    return defined $r ? $r : "refusé : $@";\n}\n\nsub main {\n    print calcul(3), "\\n";\n'
                   "    print calcul(-2);\n}\n\nmain() unless caller;\n",
    }

    def test_modules_are_imported_from_where_they_are_defined(self) -> None:
        resolver = ModuleResolver("perl", set(self.FILES))
        results = parse_perl_project(self.FILES, lambda importer, spec: resolver.resolve(importer, spec).path)
        main = results["main.pl"].ir_module
        assert main is not None, [d.message for d in results["main.pl"].diagnostics]
        found = sorted((i.source, i.import_kind, tuple(b.name for b in i.bindings), i.alias) for i in main.imports)
        self.assertEqual(found, [("lib/Calcul/Base.pm", "namespace", (), "Calcul_Base"), ("lib/Outils.pm", "symbols", ("carre",), None)])

    def test_use_lib_resolves_from_the_root_of_the_project(self) -> None:
        resolver = ModuleResolver("perl", set(self.FILES))
        self.assertEqual(resolver.resolve("main.pl", "lib;.;Calcul::Base").path, "lib/Calcul/Base.pm")
        self.assertEqual(resolver.resolve("main.pl", "lib;.;Outils").path, "lib/Outils.pm")
        self.assertEqual(resolver.resolve("main.pl", "lib;.;Absent").status, "unresolved")
        outline = outline_perl("main.pl", self.FILES["main.pl"])
        self.assertEqual(sorted(i.specifier for i in outline.imports), ["lib;Calcul::Base", "lib;Outils"])

    def test_the_layout_gives_python_module_names(self) -> None:
        layout = plan_layout(["lib/Outils.pm", "main.pl", "my-tool.pl", "json.pl"], "perl", set(), "python")
        self.assertEqual(layout.paths["lib/Outils.pm"], "lib/Outils.py")
        self.assertEqual(layout.paths["my-tool.pl"], "my_tool.py")
        self.assertEqual(layout.paths["json.pl"], "json_mod.py")  # it would hide the json module of Python

    def test_a_perl_file_is_split_into_its_top_level_elements(self) -> None:
        text = "use strict;\nuse lib 'lib';\nuse Outils qw(carre);\n\nmy $x = 1;\n\nsub f {\n    my $n = shift;\n    return $n;\n}\n\n=pod\n\n" \
               "Doc\n\n=cut\n\nprint f(1);\n"
        elements = split_elements("perl", text, outline_perl("m.pl", text))
        self.assertEqual([(e.name, e.kind, e.start, e.end) for e in elements],
                         [("import", "import", 1, 1), ("import", "import", 2, 2), ("import Outils", "import", 3, 3),
                          ("(lignes 5-5)", "code", 5, 5), ("f", "function", 7, 10), ("(lignes 18-18)", "code", 18, 18)])

    def _service(self, root: Path) -> tuple[ProjectService, str]:
        source = root / "input"
        for path, text in self.FILES.items():
            (source / path).parent.mkdir(parents=True, exist_ok=True)
            (source / path).write_text(text, encoding="utf-8")
        service = ProjectService(root / "workspaces", [root])
        project_id = str(uuid.uuid4())
        service.import_project(project_id, {"kind": "local", "path": str(source), "name": "demo", "target_language": "python"})
        return service, project_id

    def test_a_project_becomes_a_python_package_with_a_launcher(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            translation = service.overview(project_id, {})["translation"]
            target = next(Path(folder).glob("workspaces/*/target"))
            output = subprocess.run([sys.executable, "run.py", "main"], cwd=target, capture_output=True, check=True).stdout
        statuses = {f["path"]: (f["status"], f["target_path"]) for f in translation["files"]}
        self.assertEqual(statuses["main.pl"], ("translated", "main.py"))
        self.assertEqual(statuses["lib/Calcul/Base.pm"], ("translated", "lib/Calcul/Base.py"))
        self.assertIn("run.py", translation["generated"])
        self.assertEqual([s["target_command"] for s in translation["launch_scripts"]], ["python run.py main"])
        # The die of lib/Calcul/Base.py is caught by the eval of main.py: one class for the whole program.
        self.assertEqual(output.decode("utf-8"), "12\nrefusé : négatif : -2\n")

    @unittest.skipUnless(select_runner().is_isolation_available, "sandbox indisponible : le projet n'est pas exécuté")
    def test_the_sandbox_finds_the_same_behaviour(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            service, project_id = self._service(Path(folder))
            service.translate(project_id, {})
            service.validate(project_id, {"confirm_execution": True, "cases": []})
            report = service.validation(project_id, {})["report"]
        self.assertIn(report["verdict"], ("no_difference", "normalized_only"), report["message"])
        self.assertEqual([p["outcome"] for p in report["behaviour"]["programs"]], ["identical"])
        self.assertEqual(report["behaviour"]["programs"][0]["source"]["stdout"], "12\nrefusé : négatif : -2\n")
        functions = report["behaviour"]["functions"]
        self.assertTrue(functions and all(f["outcome"] in ("identical", "normalized") for f in functions))
        # Parameters have no type: several kinds of values are tried, and Perl's die messages are compared too.
        self.assertTrue(any("error" in f["source"] for f in functions))
        self.assertEqual(set(report["environment"]["runtimes"]), {"python", "perl"})
        self.assertEqual(json.loads(json.dumps(report["syntax"]["source"]))["status"], "passed")


class CatalogueTests(unittest.TestCase):
    def test_the_catalogue_is_written_in_perl_and_covers_every_construct(self) -> None:
        cases = suite.load_catalog("perl->python")
        self.assertTrue(all(p.endswith((".pl", ".pm")) for c in cases for p in c.files))
        self.assertEqual({c.construct for c in cases}, set(suite.CONSTRUCTS))


if __name__ == "__main__":
    unittest.main()
