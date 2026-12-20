"""Print, in Markdown, whether the sandbox works on this machine: `python3 -m sandbox.report`.

Used by the CI, where tests needing the sandbox are skipped when it is missing: the summary
says so, instead of letting skipped tests pass for successful ones.
"""

from __future__ import annotations

import platform

from .detection import evaluate_backends, select_runner


def main() -> int:
    runner = select_runner()
    status = runner.status()
    print(f"## Sandbox — {platform.system()} {platform.machine()}\n")
    if runner.is_isolation_available:
        print(f"Disponible ({status.name}) : les tests d'exécution isolée et la suite de conformité sont exécutés.\n")
    else:
        print(f"**Indisponible** : {status.reason}\n")
        print("Les tests qui exécutent du code sont **ignorés**, pas réussis. Toute exécution est refusée.\n")
        print("::warning title=Sandbox indisponible::Tests d'exécution ignorés : " + status.reason)
    for backend in evaluate_backends(runner):
        print(f"- {backend.name} : {'disponible' if backend.available else 'non'} — {backend.reason}")
        for check in backend.checks:
            print(f"  - {check['name']} : {'ok' if check['passed'] else 'ÉCHEC'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
