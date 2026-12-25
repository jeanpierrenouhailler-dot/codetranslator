# Guest program (R side). Runs in the sandbox, next to the code it observes.
#
# Usage: Rscript harness.R compile|calls|tests, with the plan in /opt/ct/plan.json.
# Writes one JSON line per event in /out/result, so that a hang loses only what follows it.
# Values are encoded as harness.py encodes those of a program translated from R (its R mode): an atomic vector is
# {"t": "rvec", "v": {"type", "items", "names"}}, a list {"t": "rlist", "v": [...], "names": ...}; a double is written
# with %.17g, as C writes it on both sides. Only the base packages of R are used (no jsonlite).
ct_limit <- 10000L
ct_out <- file("/out/result", open = "ab")

# -- JSON ---------------------------------------------------------------------------------------------------
ct_json_string <- function(s) {
  s <- enc2utf8(s)
  chars <- strsplit(s, "", useBytes = FALSE)[[1]]
  codes <- vapply(chars, utf8ToInt, integer(1), USE.NAMES = FALSE)
  out <- character(length(chars))
  for (i in seq_along(chars)) {
    code <- codes[i]
    out[i] <- if (chars[i] == "\"") "\\\"" else if (chars[i] == "\\") "\\\\" else if (is.na(code)) "?" else
      if (code < 32L || code == 127L) sprintf("\\u%04x", code) else chars[i]
  }
  paste0("\"", paste(out, collapse = ""), "\"")
}

ct_json <- function(x) {
  if (is.null(x)) return("null")
  if (is.list(x)) {
    if (!is.null(names(x))) {
      keys <- names(x)
      parts <- vapply(seq_along(x), function(i) paste0(ct_json_string(keys[i]), ":", ct_json(x[[i]])), character(1))
      return(paste0("{", paste(parts, collapse = ","), "}"))
    }
    parts <- vapply(x, ct_json, character(1))
    return(paste0("[", paste(parts, collapse = ","), "]"))
  }
  if (inherits(x, "ct_raw")) return(unclass(x))
  if (is.logical(x)) return(if (is.na(x)) "null" else if (x) "true" else "false")
  if (is.character(x)) return(if (is.na(x)) "null" else ct_json_string(x))
  if (is.numeric(x)) return(if (is.na(x)) "null" else format(x, scientific = FALSE))
  stop("ct_json: valeur inattendue")
}

ct_emit <- function(event) {
  writeLines(ct_json(event), ct_out, useBytes = TRUE)
  flush(ct_out)
}

# A small JSON reader: objects become named lists (class ct_object), arrays lists, numbers doubles.
ct_parse_json <- function(text) {
  chars <- strsplit(text, "")[[1]]
  pos <- 1L
  n <- length(chars)
  skip <- function() {
    while (pos <= n && chars[pos] %in% c(" ", "\n", "\r", "\t")) pos <<- pos + 1L
  }
  value <- function() {
    skip()
    ch <- chars[pos]
    if (ch == "{") {
      pos <<- pos + 1L
      keys <- character(0)
      items <- list()
      skip()
      if (chars[pos] == "}") {
        pos <<- pos + 1L
        return(structure(list(), names = character(0), class = "ct_object"))
      }
      repeat {
        skip()
        key <- string()
        skip()
        pos <<- pos + 1L  # :
        items[length(items) + 1L] <- list(value())
        keys <- c(keys, key)
        skip()
        if (chars[pos] == ",") {
          pos <<- pos + 1L
        } else {
          pos <<- pos + 1L
          break
        }
      }
      names(items) <- keys
      return(structure(items, class = "ct_object"))
    }
    if (ch == "[") {
      pos <<- pos + 1L
      items <- list()
      skip()
      if (chars[pos] == "]") {
        pos <<- pos + 1L
        return(items)
      }
      repeat {
        items[length(items) + 1L] <- list(value())
        skip()
        if (chars[pos] == ",") {
          pos <<- pos + 1L
        } else {
          pos <<- pos + 1L
          break
        }
      }
      return(items)
    }
    if (ch == "\"") return(string())
    if (ch == "t") { pos <<- pos + 4L; return(TRUE) }
    if (ch == "f") { pos <<- pos + 5L; return(FALSE) }
    if (ch == "n") { pos <<- pos + 4L; return(NULL) }
    start <- pos
    while (pos <= n && chars[pos] %in% c("-", "+", ".", "e", "E", as.character(0:9))) pos <<- pos + 1L
    as.numeric(paste(chars[start:(pos - 1L)], collapse = ""))
  }
  string <- function() {
    pos <<- pos + 1L
    out <- character(0)
    repeat {
      ch <- chars[pos]
      if (ch == "\"") {
        pos <<- pos + 1L
        break
      }
      if (ch == "\\") {
        esc <- chars[pos + 1L]
        pos <<- pos + 2L
        if (esc == "u") {
          code <- strtoi(paste(chars[pos:(pos + 3L)], collapse = ""), 16L)
          pos <<- pos + 4L
          if (code >= 0xD800 && code <= 0xDBFF && chars[pos] == "\\" && chars[pos + 1L] == "u") {
            low <- strtoi(paste(chars[(pos + 2L):(pos + 5L)], collapse = ""), 16L)
            pos <<- pos + 6L
            code <- 0x10000 + (code - 0xD800) * 1024 + (low - 0xDC00)
          }
          out <- c(out, intToUtf8(code))
        } else {
          out <- c(out, switch(esc, n = "\n", t = "\t", r = "\r", b = "\b", f = "\f", esc))
        }
      } else {
        out <- c(out, ch)
        pos <<- pos + 1L
      }
    }
    paste(out, collapse = "")
  }
  value()
}

# -- values -------------------------------------------------------------------------------------------------
# A value of the plan (JSON) as an R value: a number is a double, an array of numbers (of strings, of booleans) a
# vector, any other array a list, an object a named list. harness.py builds the same values on the Python side.
ct_r_value <- function(x) {
  if (inherits(x, "ct_object")) {
    keys <- names(x)
    items <- lapply(unclass(x), ct_r_value)
    names(items) <- keys
    return(items)
  }
  if (is.list(x)) {
    if (length(x) == 0L) return(list())
    scalar <- vapply(x, function(v) !is.list(v) && !is.null(v) && length(v) == 1L, logical(1))
    if (all(scalar)) {
      kinds <- unique(vapply(x, typeof, character(1)))
      if (length(kinds) == 1L) return(unlist(x))
    }
    return(lapply(x, ct_r_value))
  }
  x
}

ct_double <- function(v) {
  if (is.na(v) && !is.nan(v)) return(NULL)
  if (is.nan(v)) return("nan")
  if (is.infinite(v)) return(if (v > 0) "inf" else "-inf")
  if (v == 0 && 1 / v < 0) return("-0")
  sprintf("%.17g", v)
}

ct_text <- function(s) if (nchar(s, type = "bytes") > ct_limit) substr(s, 1L, ct_limit) else s

ct_encode <- function(x, depth = 0L) {
  if (is.null(x)) return(list(t = "null"))
  if (is.function(x)) return(list(t = "opaque", v = "closure"))
  if (!is.null(attributes(x)) && !identical(names(attributes(x)), "names")) return(list(t = "opaque", v = class(x)[1L]))
  if (is.list(x)) {
    if (length(x) > ct_limit || depth >= 20L) return(list(t = "opaque", v = "list"))
    out <- list(t = "rlist", v = lapply(unname(x), ct_encode, depth = depth + 1L))
    if (!is.null(names(x))) out$names <- as.list(names(x))
    return(out)
  }
  type <- typeof(x)
  if (!type %in% c("logical", "integer", "double", "character") || length(x) > ct_limit) return(list(t = "opaque", v = type))
  items <- lapply(seq_along(x), function(i) {
    v <- x[[i]]
    if (is.na(v) && !(type == "double" && is.nan(v))) return(NULL)
    switch(type, logical = v, integer = structure(sprintf("%d", v), class = "ct_str"), double = ct_double(v), character = ct_text(v))
  })
  items <- lapply(items, function(v) if (inherits(v, "ct_str")) unclass(v) else v)
  value <- list(type = type, items = items)
  if (!is.null(names(x))) value$names <- lapply(names(x), function(k) if (is.na(k)) NULL else k)
  list(t = "rvec", v = value)
}

ct_error <- function(e) list(name = class(e)[1L], message = ct_text(conditionMessage(e)))

# -- modes ---------------------------------------------------------------------------------------------------
ct_compile <- function(plan) {
  for (path in unlist(plan$files)) {
    event <- list(path = path, syntax = NULL, compile = NULL)
    problem <- tryCatch({
      parse(file = path, keep.source = FALSE, encoding = "UTF-8")
      NULL
    }, error = function(e) conditionMessage(e))
    if (!is.null(problem)) {
      found <- regmatches(problem, regexec(":([0-9]+):[0-9]+: ([^\n]*)", problem))[[1]]
      text <- if (length(found)) paste0("Ligne ", found[2], " : ", found[3]) else paste0("Ligne ? : ", problem)
      event$syntax <- text
      event$compile <- text
    }
    ct_emit(event)
  }
}

ct_loaded <- character(0)

ct_load <- function(path) {
  if (!path %in% ct_loaded) {
    ct_loaded <<- c(ct_loaded, path)
    source(path, local = globalenv(), print.eval = TRUE, encoding = "UTF-8")
  }
}

ct_calls <- function(plan) {
  for (item in plan$cases) {
    id <- item$id
    ct_emit(list(id = id, state = "start"))
    con <- rawConnection(raw(0), "w")
    sink(con)
    loaded <- tryCatch({
      ct_load(item$module)
      if (!exists(item$`function`, envir = globalenv(), mode = "function")) {
        stop(sprintf("could not find function \"%s\"", item$`function`))
      }
      NULL
    }, error = function(e) e)
    if (!is.null(loaded)) {
      sink()
      close(con)
      ct_emit(list(id = id, state = "unavailable", error = ct_error(loaded)))
      next
    }
    fn <- get(item$`function`, envir = globalenv(), mode = "function")
    args <- lapply(item$args, ct_r_value)
    result <- tryCatch(list(value = ct_encode(withCallingHandlers(do.call(fn, args), warning = function(w) {
      message("Warning message:\n", conditionMessage(w))
      invokeRestart("muffleWarning")
    }))), error = function(e) list(error = ct_error(e)))
    sink()
    printed <- rawToChar(rawConnectionValue(con))
    close(con)
    Encoding(printed) <- "UTF-8"
    ct_emit(c(list(id = id, state = "done", stdout = ct_text(printed), args_after = lapply(args, ct_encode)), result))
  }
}

ct_tests <- function(plan) {
  for (item in plan$modules) {
    key <- item$key
    con <- rawConnection(raw(0), "w")
    sink(con)
    before <- ls(globalenv())
    loaded <- tryCatch({
      ct_load(item$module)
      NULL
    }, error = function(e) e)
    sink()
    close(con)
    if (!is.null(loaded)) {
      ct_emit(list(id = key, state = "unavailable", error = ct_error(loaded)))
      next
    }
    for (name in setdiff(ls(globalenv()), before)) {
      value <- get(name, envir = globalenv())
      if (!is.function(value) || !startsWith(tolower(name), "test") || startsWith(name, "ct_")) next
      id <- paste0(key, "::", name)
      ct_emit(list(id = id, state = "start"))
      con <- rawConnection(raw(0), "w")
      sink(con)
      problem <- tryCatch({
        value()
        NULL
      }, error = function(e) paste0(class(e)[1L], ": ", conditionMessage(e)))
      sink()
      close(con)
      if (is.null(problem)) {
        ct_emit(list(id = id, state = "passed", message = ""))
      } else {
        ct_emit(list(id = id, state = "failed", message = ct_text(problem)))
      }
    }
  }
}

ct_plan <- ct_parse_json(paste(readLines("/opt/ct/plan.json", encoding = "UTF-8", warn = FALSE), collapse = "\n"))
ct_mode <- commandArgs(trailingOnly = TRUE)[1L]
ct_modes <- list(compile = ct_compile, calls = ct_calls, tests = ct_tests)
if (is.na(ct_mode) || is.null(ct_modes[[ct_mode]])) {
  cat("mode inconnu\n", file = stderr())
  quit(status = 2L)
}
ct_modes[[ct_mode]](ct_plan)
ct_emit(list(id = "", state = "end"))
