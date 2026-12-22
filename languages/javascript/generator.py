"""Structured IR -> JavaScript (ES2022 modules), with the types in JSDoc comments.

The code is the one of the TypeScript generator, minus the type syntax: same helpers, same
equivalence rules, same runtime. `tsc --checkJs --strict` reads the JSDoc types, so the
generated JavaScript is type-checked as strictly as the TypeScript.
"""

from __future__ import annotations

from languages.typescript.generator import TypeScriptGenerator

_HELPERS = {
    "__pyIndex": """\
/**
 * Index Python : négatif depuis la fin, exception hors des limites.
 * @param {number} length
 * @param {number} index
 * @param {string} [message]
 * @returns {number}
 */
function __pyIndex(length, index, message = "list index out of range") {
  const position = index < 0 ? index + length : index;
  if (!Number.isInteger(position)) {
    throw new TypeError("list indices must be integers or slices, not float");
  }
  if (position < 0 || position >= length) {
    throw new RangeError(message);
  }
  return position;
}""",
    "__pyItem": """\
/**
 * Lecture Python values[index] ; une chaîne est indexée par caractère, pas par unité UTF-16.
 * @template T
 * @param {ArrayLike<T>} values
 * @param {number} index
 * @returns {T}
 */
function __pyItem(values, index) {
  if (typeof values === "string") {
    const characters = /** @type {ArrayLike<T>} */ (/** @type {unknown} */ (Array.from(values)));
    return characters[__pyIndex(characters.length, index, "string index out of range")];
  }
  return values[__pyIndex(values.length, index)];
}""",
    "__pyStoreItem": """\
/**
 * Écriture Python values[index] = value ; la valeur est évaluée en premier, comme en Python.
 * @template T
 * @param {T} value
 * @param {T[]} values
 * @param {number} index
 * @returns {void}
 */
function __pyStoreItem(value, values, index) {
  values[__pyIndex(values.length, index, "list assignment index out of range")] = value;
}""",
    "__pyMod": """\
/**
 * Modulo Python : le résultat a le signe du diviseur (même calcul que CPython), zéro lève une exception.
 * @param {number} value
 * @param {number} divisor
 * @param {string} message
 * @returns {number}
 */
function __pyMod(value, divisor, message) {
  if (divisor === 0) {
    throw new RangeError(message);
  }
  const rest = value % divisor;
  return rest !== 0 && rest < 0 !== divisor < 0 ? rest + divisor : rest;
}""",
    "__pyDivisor": """\
/**
 * Diviseur Python : zéro lève une exception au lieu de donner Infinity ou NaN.
 * @param {number} value
 * @param {string} message
 * @returns {number}
 */
function __pyDivisor(value, message) {
  if (value === 0) {
    throw new RangeError(message);
  }
  return value;
}""",
}


class JavaScriptGenerator(TypeScriptGenerator):
    typed = False
    helpers = _HELPERS
