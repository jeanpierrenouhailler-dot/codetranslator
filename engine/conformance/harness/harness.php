<?php
// Guest program (PHP side). Runs in the sandbox, next to the code it observes.
//
// Usage: harness.php compile|calls|tests, with the plan in /opt/ct/plan.json.
// Writes one JSON line per event in /out/result, so that a hang loses only what follows it.
// Values are encoded as harness.py encodes the Python ones (its PHP mode): a string is its bytes, one character
// each; an array is a list ("array") or ordered pairs of keys and values ("map").
const CT_LIMIT = 10000;
$CT_OUT = fopen("/out/result", "ab");

function ct_emit(array $event): void
{
    global $CT_OUT;
    fwrite($CT_OUT, json_encode($event, JSON_UNESCAPED_SLASHES | JSON_PRESERVE_ZERO_FRACTION) . "\n");
    fflush($CT_OUT);
}

// The bytes of a PHP string, one character each (U+0000 to U+00FF): JSON then carries any string.
function ct_text(string $value): string
{
    if (strlen($value) > CT_LIMIT) {
        $value = substr($value, 0, CT_LIMIT);
    }
    return preg_replace_callback('/[\x80-\xff]/', fn($m) => chr(0xC0 | (ord($m[0]) >> 6)) . chr(0x80 | (ord($m[0]) & 0x3F)), $value);
}

function ct_hex(int $value): string
{
    if ($value === PHP_INT_MIN) {
        return "-0x8000000000000000";
    }
    return $value < 0 ? "-0x" . dechex(-$value) : "0x" . dechex($value);
}

function ct_encode(mixed $value, int $depth = 0): array
{
    if ($value === null) {
        return ["t" => "null"];
    }
    if (is_bool($value)) {
        return ["t" => "bool", "v" => $value];
    }
    if (is_int($value)) {
        return ["t" => "int", "v" => ct_hex($value)];
    }
    if (is_float($value)) {
        if (is_nan($value)) {
            return ["t" => "float", "v" => "nan"];
        }
        if (is_infinite($value)) {
            return ["t" => "float", "v" => $value > 0 ? "inf" : "-inf"];
        }
        if ($value == 0.0 && fdiv(1.0, $value) < 0) {
            return ["t" => "float", "v" => "-0.0"];
        }
        if (floor($value) == $value) {
            return ["t" => "float", "v" => sprintf("%.0f", $value), "integral" => true];  // exact for an integral double
        }
        return ["t" => "float", "v" => json_encode($value)];  // serialize_precision -1: the shortest exact writing
    }
    if (is_string($value)) {
        return strlen($value) > CT_LIMIT ? ["t" => "opaque", "v" => "string"] : ["t" => "string", "v" => ct_text($value)];
    }
    if (is_array($value)) {
        if (count($value) > CT_LIMIT || $depth >= 20) {
            return ["t" => "opaque", "v" => "array"];
        }
        if (array_is_list($value)) {
            return ["t" => "array", "v" => array_map(fn($v) => ct_encode($v, $depth + 1), $value)];
        }
        $pairs = [];
        foreach ($value as $k => $v) {
            $pairs[] = [ct_encode($k), ct_encode($v, $depth + 1)];
        }
        return ["t" => "map", "v" => $pairs];
    }
    return ["t" => "opaque", "v" => is_object($value) ? get_class($value) : gettype($value)];
}

function ct_error(Throwable $error): array
{
    return ["name" => get_class($error), "message" => ct_text($error->getMessage())];
}

function ct_load(string $path): void
{
    require_once $path;  // relative to /work, the folder of the project: the same file as a require_once of the program
}

function ct_compile(array $plan): void
{
    foreach ($plan["files"] as $path) {
        $event = ["path" => $path, "syntax" => null, "compile" => null];
        $process = proc_open([PHP_BINARY, "-n", "-d", "display_errors=1", "-d", "log_errors=0", "-l", $path],
            [1 => ["pipe", "w"], 2 => ["pipe", "w"]], $pipes);
        $printed = stream_get_contents($pipes[1]) . stream_get_contents($pipes[2]);
        fclose($pipes[1]);
        fclose($pipes[2]);
        if (proc_close($process) !== 0) {
            $first = "erreur de syntaxe";
            $line = "?";
            foreach (explode("\n", $printed) as $text) {
                if (preg_match('/error:\s*(.*?) in \S+ on line (\d+)/', $text, $m)) {
                    $first = $m[1];
                    $line = $m[2];
                    break;
                }
            }
            $event["syntax"] = $event["compile"] = "Ligne $line : " . ct_text($first);
        }
        ct_emit($event);
    }
}

function ct_calls(array $plan): void
{
    foreach ($plan["cases"] as $item) {
        $id = $item["id"];
        ct_emit(["id" => $id, "state" => "start"]);
        ob_start();
        try {
            ct_load($item["module"]);
            if (!function_exists($item["function"])) {
                throw new Error("Call to undefined function " . $item["function"] . "()");
            }
        } catch (Throwable $error) {
            ob_end_clean();
            ct_emit(["id" => $id, "state" => "unavailable", "error" => ct_error($error)]);
            continue;
        }
        $args = $item["args"];
        $result = [];
        try {
            $result["value"] = ct_encode(($item["function"])(...$args));
        } catch (Throwable $error) {
            $result["error"] = ct_error($error);
        }
        $printed = ob_get_clean();
        ct_emit(["id" => $id, "state" => "done", "stdout" => ct_text((string)$printed),
            "args_after" => array_map(fn($a) => ct_encode($a), $args)] + $result);
    }
}

function ct_tests(array $plan): void
{
    foreach ($plan["modules"] as $item) {
        $key = $item["key"];
        ob_start();
        try {
            ct_load($item["module"]);
        } catch (Throwable $error) {
            ob_end_clean();
            ct_emit(["id" => $key, "state" => "unavailable", "error" => ct_error($error)]);
            continue;
        }
        ob_end_clean();
        $file = realpath($item["module"]);
        foreach (get_defined_functions()["user"] as $lowered) {
            $function = new ReflectionFunction($lowered);
            $name = $function->getName();
            if ($function->getFileName() !== $file || stripos($name, "test") !== 0 || str_starts_with($name, "ct_")) {
                continue;
            }
            $id = "$key::$name";
            ct_emit(["id" => $id, "state" => "start"]);
            ob_start();
            try {
                $name();
                ct_emit(["id" => $id, "state" => "passed", "message" => ""]);
            } catch (Throwable $error) {
                $e = ct_error($error);
                ct_emit(["id" => $id, "state" => "failed", "message" => substr($e["name"] . ": " . $e["message"], 0, CT_LIMIT)]);
            }
            ob_end_clean();
        }
    }
}

$plan = json_decode(file_get_contents("/opt/ct/plan.json"), true);
$modes = ["compile" => "ct_compile", "calls" => "ct_calls", "tests" => "ct_tests"];
$mode = $modes[$argv[1] ?? ""] ?? null;
if ($mode === null) {
    fwrite(STDERR, "mode inconnu\n");
    exit(2);
}
$mode($plan);
ct_emit(["id" => "", "state" => "end"]);
