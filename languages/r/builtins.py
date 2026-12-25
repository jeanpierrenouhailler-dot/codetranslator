"""The functions of R the translation knows: their parameters in R's order, and the helper of rrt.py that does them.

A parameter is written as R names it; "..." marks where the extra arguments go; a name that starts with "!" is a
parameter of R the translation refuses when it is given. Every other function is refused with the reason below.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Builtin:
    helper: str
    params: tuple[str, ...]
    effect: bool = False  # writes or stops the program (cat, print, stop…)
    invisible: bool = False  # its value is not printed at the top level
    pass_names: bool = False  # the named extra arguments go to FUN as Python keywords (lapply…)


def _b(helper: str, *params: str, **flags: object) -> Builtin:
    return Builtin(helper, params, **flags)  # type: ignore[arg-type]


BUILTINS: dict[str, Builtin] = {
    "c": _b("_r_c", "..."),
    "list": _b("_r_list", "..."),
    "length": _b("_r_length", "x"),
    "names": _b("_r_names", "x"),
    "setNames": _b("_r_setNames", "object", "nm"),
    "unname": _b("_r_unname", "obj", "!force"),
    "vector": _b("_r_vector", "mode", "length"),
    "numeric": _b("_r_numeric", "length"),
    "double": _b("_r_numeric", "length"),
    "integer": _b("_r_integer", "length"),
    "character": _b("_r_character", "length"),
    "logical": _b("_r_logical", "length"),
    "seq": _b("_r_seq", "from", "to", "by", "length.out", "along.with"),
    "seq_len": _b("_r_seq_len", "length.out"),
    "seq_along": _b("_r_seq_along", "along.with"),
    "rep": _b("_r_rep", "x", "times", "each", "length.out"),
    "rep_len": _b("_r_rep_len", "x", "length.out"),
    "rev": _b("_r_rev", "x"),
    "sort": _b("_r_sort", "x", "decreasing", "!na.last"),
    "order": _b("_r_order", "...", "!na.last", "decreasing", "!method"),
    "unique": _b("_r_unique", "x", "!incomparables"),
    "duplicated": _b("_r_duplicated", "x", "!incomparables"),
    "which": _b("_r_which", "x", "!arr.ind", "!useNames"),
    "which.max": _b("_r_which_max", "x"),
    "which.min": _b("_r_which_min", "x"),
    "any": _b("_r_any", "...", "na.rm"),
    "all": _b("_r_all", "...", "na.rm"),
    "sum": _b("_r_sum", "...", "na.rm"),
    "prod": _b("_r_prod", "...", "na.rm"),
    "max": _b("_r_max", "...", "na.rm"),
    "min": _b("_r_min", "...", "na.rm"),
    "range": _b("_r_range", "...", "na.rm"),
    "mean": _b("_r_mean", "x", "!trim", "na.rm"),
    "median": _b("_r_median", "x", "na.rm"),
    "var": _b("_r_var", "x", "!y", "na.rm"),
    "sd": _b("_r_sd", "x", "na.rm"),
    "cumsum": _b("_r_cumsum", "x"),
    "cumprod": _b("_r_cumprod", "x"),
    "cummax": _b("_r_cummax", "x"),
    "cummin": _b("_r_cummin", "x"),
    "abs": _b("_r_abs", "x"),
    "sqrt": _b("_r_sqrt", "x"),
    "exp": _b("_r_exp", "x"),
    "log": _b("_r_log", "x", "base"),
    "log2": _b("_r_log2", "x"),
    "log10": _b("_r_log10", "x"),
    "log1p": _b("_r_log1p", "x"),
    "sin": _b("_r_sin", "x"),
    "cos": _b("_r_cos", "x"),
    "tan": _b("_r_tan", "x"),
    "asin": _b("_r_asin", "x"),
    "acos": _b("_r_acos", "x"),
    "atan": _b("_r_atan", "x"),
    "floor": _b("_r_floor", "x"),
    "ceiling": _b("_r_ceiling", "x"),
    "trunc": _b("_r_trunc", "x"),
    "sign": _b("_r_sign", "x"),
    "round": _b("_r_round", "x", "digits"),
    "signif": _b("_r_signif", "x", "digits"),
    "is.na": _b("_r_is_na", "x"),
    "is.nan": _b("_r_is_nan", "x"),
    "is.finite": _b("_r_is_finite", "x"),
    "is.infinite": _b("_r_is_infinite", "x"),
    "is.null": _b("_r_is_null", "x"),
    "is.numeric": _b("_r_is_numeric", "x"),
    "is.character": _b("_r_is_character", "x"),
    "is.logical": _b("_r_is_logical", "x"),
    "is.integer": _b("_r_is_integer", "x"),
    "is.double": _b("_r_is_double", "x"),
    "is.function": _b("_r_is_function", "x"),
    "is.list": _b("_r_is_list", "x"),
    "is.vector": _b("_r_is_vector", "x", "!mode"),
    "is.atomic": _b("_r_is_atomic", "x"),
    "as.integer": _b("_r_as_integer", "x"),
    "as.numeric": _b("_r_as_numeric", "x"),
    "as.double": _b("_r_as_numeric", "x"),
    "as.character": _b("_r_as_character", "x"),
    "as.logical": _b("_r_as_logical", "x"),
    "as.list": _b("_r_as_list", "x"),
    "as.vector": _b("_r_as_vector", "x", "!mode"),
    "typeof": _b("_r_typeof_", "x"),
    "class": _b("_r_class", "x"),
    "mode": _b("_r_mode", "x"),
    "identical": _b("_r_identical", "x", "y"),
    "all.equal": _b("_r_all_equal", "target", "current", "...", "tolerance"),
    "isTRUE": _b("_r_isTRUE", "x"),
    "isFALSE": _b("_r_isFALSE", "x"),
    "xor": _b("_r_xor", "x", "y"),
    "ifelse": _b("_r_ifelse", "test", "yes", "no"),
    "nchar": _b("_r_nchar", "x", "type", "!allowNA", "!keepNA"),
    "substr": _b("_r_substr", "x", "start", "stop"),
    "substring": _b("_r_substring", "text", "first", "last"),
    "toupper": _b("_r_toupper", "x"),
    "tolower": _b("_r_tolower", "x"),
    "casefold": _b("_r_casefold", "x", "upper"),
    "strrep": _b("_r_strrep", "x", "times"),
    "trimws": _b("_r_trimws", "x", "which", "!whitespace"),
    "startsWith": _b("_r_startsWith", "x", "prefix"),
    "endsWith": _b("_r_endsWith", "x", "suffix"),
    "chartr": _b("_r_chartr", "old", "new", "x"),
    "strtoi": _b("_r_strtoi", "x", "base"),
    "utf8ToInt": _b("_r_utf8ToInt", "x"),
    "intToUtf8": _b("_r_intToUtf8", "x", "multiple"),
    "paste": _b("_r_paste", "...", "sep", "collapse", "!recycle0"),
    "paste0": _b("_r_paste0", "...", "collapse", "!recycle0"),
    "toString": _b("_r_toString", "x", "...", "collapse"),
    "sprintf": _b("_r_sprintf", "fmt", "..."),
    "format": _b("_r_format", "x", "trim", "digits", "nsmall", "justify", "width", "!na.encode", "!scientific", "big.mark"),
    "formatC": _b("_r_formatC", "x", "width", "digits", "format", "flag", "!mode", "big.mark"),
    "strsplit": _b("_r_strsplit", "x", "split", "fixed", "perl", "!useBytes"),
    "sub": _b("_r_sub", "pattern", "replacement", "x", "ignore.case", "perl", "fixed", "!useBytes"),
    "gsub": _b("_r_gsub", "pattern", "replacement", "x", "ignore.case", "perl", "fixed", "!useBytes"),
    "grepl": _b("_r_grepl", "pattern", "x", "ignore.case", "perl", "fixed", "!useBytes"),
    "grep": _b("_r_grep", "pattern", "x", "ignore.case", "perl", "value", "fixed", "!useBytes", "!invert"),
    "match": _b("_r_match", "x", "table", "nomatch", "!incomparables"),
    "setdiff": _b("_r_setdiff", "x", "y"),
    "union": _b("_r_union", "x", "y"),
    "intersect": _b("_r_intersect", "x", "y"),
    "is.element": _b("_r_in", "el", "table"),
    "head": _b("_r_head", "x", "n"),
    "tail": _b("_r_tail", "x", "n"),
    "append": _b("_r_append", "x", "values", "after"),
    "unlist": _b("_r_unlist", "x", "!recursive", "use.names"),
    "lapply": _b("_r_lapply", "X", "FUN", "...", pass_names=True),
    "sapply": _b("_r_sapply", "X", "FUN", "...", "simplify", "USE.NAMES", pass_names=True),
    "vapply": _b("_r_vapply", "X", "FUN", "FUN.VALUE", "...", "USE.NAMES", pass_names=True),
    "Map": _b("_r_Map", "f", "..."),
    "Filter": _b("_r_Filter", "f", "x"),
    "Reduce": _b("_r_Reduce", "f", "x", "init", "right", "accumulate", "!simplify"),
    "do.call": _b("_r_do_call", "what", "args", "!quote", "!envir"),
    "Negate": _b("_r_Negate", "f"),
    "identity": _b("_r_identity", "x"),
    "cat": _b("_r_cat", "...", "file", "sep", "fill", "!labels", "!append", effect=True, invisible=True),
    "print": _b("_r_print", "x", "digits", "quote", effect=True, invisible=True),
    "message": _b("_r_message", "...", "!domain", "appendLF", effect=True, invisible=True),
    "writeLines": _b("_r_writeLines", "text", "con", "sep", "!useBytes", effect=True, invisible=True),
    "invisible": _b("_r_invisible", "x", invisible=True),
    "stop": _b("_r_stop", "...", "call.", "!domain", effect=True),
    "warning": _b("_r_warning", "...", "call.", "!immediate.", "!noBreaks.", "!domain", effect=True, invisible=True),
    "conditionMessage": _b("_r_conditionMessage", "c"),
    "quit": _b("_r_quit", "save", "status", "!runLast", effect=True, invisible=True),
    "q": _b("_r_quit", "save", "status", "!runLast", effect=True, invisible=True),
    "stderr": _b("_r_stderr"),
    "stdout": _b("_r_stdout"),
    "bitwAnd": _b("_r_bitwAnd", "a", "b"),
    "bitwOr": _b("_r_bitwOr", "a", "b"),
    "bitwXor": _b("_r_bitwXor", "a", "b"),
}

# Operators as functions (Reduce(`+`, x), sapply(x, `-`)…).
OPERATORS = {
    "+": "_r_add", "-": "_r_subtract", "*": "_r_mul", "/": "_r_div", "^": "_r_pow", "%%": "_r_mod", "%/%": "_r_idiv",
    "==": "_r_eq", "!=": "_r_ne", "<": "_r_lt", ">": "_r_gt", "<=": "_r_le", ">=": "_r_ge", "&": "_r_and_v", "|": "_r_or_v",
    "%in%": "_r_in",
}

# Values R defines (pi, letters…): name -> (type, items).
CONSTANTS: dict[str, tuple[str, tuple[object, ...]]] = {
    "pi": ("double", (3.141592653589793,)),
    "T": ("logical", (True,)),
    "F": ("logical", (False,)),
    "LETTERS": ("character", tuple(chr(c) for c in range(65, 91))),
    "letters": ("character", tuple(chr(c) for c in range(97, 123))),
    "month.name": ("character", ("January", "February", "March", "April", "May", "June", "July", "August", "September",
                                 "October", "November", "December")),
    "month.abb": ("character", ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")),
}

# The functions refused with a precise reason (the others: « fonction R non prise en charge »).
_FAMILIES = {
    "MATRIX_UNSUPPORTED": ("Les matrices et tableaux ne sont pas pris en charge", (
        "matrix", "array", "dim", "nrow", "ncol", "NROW", "NCOL", "t", "apply", "cbind", "rbind", "outer", "diag", "solve", "crossprod",
        "colSums", "rowSums", "colMeans", "rowMeans", "det", "mapply", "rapply", "aperm", "sweep", "dimnames", "rownames", "colnames")),
    "DATAFRAME_UNSUPPORTED": ("Les data.frame ne sont pas pris en charge", (
        "data.frame", "read.csv", "write.csv", "read.table", "merge", "aggregate", "subset", "transform", "with", "within", "str",
        "summary", "tapply", "split", "by", "expand.grid", "stack")),
    "FACTOR_UNSUPPORTED": ("Les facteurs ne sont pas pris en charge", ("factor", "levels", "nlevels", "as.factor", "table", "cut",
                                                                          "droplevels", "relevel", "tabulate", "interaction")),
    "OBJECT_UNSUPPORTED": ("Les objets (S3, S4, R5, environnements) ne sont pas pris en charge", (
        "structure", "attr", "attributes", "inherits", "unclass", "UseMethod", "NextMethod", "setClass", "new", "setRefClass",
        "setGeneric", "setMethod", "R6Class", "environment", "new.env", "local", "assign", "get", "get0", "exists", "rm", "sys.function",
        "sys.call", "match.call", "match.arg", "missing", "nargs", "on.exit", "Recall", "emptyenv", "globalenv", "parent.frame",
        "environmentName", "body", "formals", "args", "arity", "invokeRestart", "withCallingHandlers", "signalCondition",
        "simpleError", "simpleCondition", "simpleWarning", "conditionCall", "tryInvokeRestart", "warningCondition", "errorCondition")),
    "METAPROGRAMMING_UNSUPPORTED": ("La métaprogrammation n'est pas prise en charge", (
        "quote", "bquote", "substitute", "deparse", "eval", "evalq", "parse", "expression", "as.name", "as.symbol", "call", "as.call",
        "match.fun", "body<-", "Sys.setenv", "options", "getOption")),
    "RANDOM_UNSUPPORTED": ("Le hasard n'est pas pris en charge (le générateur de R n'est pas reproduit)", (
        "set.seed", "sample", "runif", "rnorm", "rbinom", "rpois", "rexp", "sample.int", "rgamma", "rbeta")),
    "IO_UNSUPPORTED": ("Les fichiers, l'entrée standard, la date et l'heure ne sont pas pris en charge", (
        "readline", "readLines", "scan", "file", "readRDS", "saveRDS", "load", "save", "sink", "Sys.time", "Sys.Date", "date",
        "Sys.getenv", "Sys.sleep", "system", "system2", "file.exists", "list.files", "dir.create", "unlink", "writeBin", "readBin",
        "url", "download.file", "proc.time", "system.time", "format.Date", "as.Date", "Sys.setlocale", "commandArgs", "interactive")),
    "REGEX_UNSUPPORTED": ("Ces fonctions d'expressions régulières ne sont pas prises en charge", (
        "regmatches", "regexpr", "gregexpr", "regexec", "agrep", "agrepl", "sprintf<-", "regmatches<-")),
}
REFUSED: dict[str, tuple[str, str]] = {name: (code, reason) for code, (reason, names) in _FAMILIES.items() for name in names}

# Packages whose library() call changes nothing: they are attached by default in Rscript.
BASE_PACKAGES = frozenset({"base", "stats", "utils", "methods", "graphics", "grDevices", "datasets"})
