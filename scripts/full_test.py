"""Full test run of the last commit without any AI: python scripts/full_test.py

Builds the image from the commit itself, runs the backend tests in parallel parts and the panel
in a real browser, and writes the short TEST_REPORT.md. DEV containers and data are not touched.
"""

import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "TEST_REPORT.md"
IMAGE, NAME, PARTS, PORT = "jarvisbusiness-tests:dev", "jarvis-full-test", 6, 8199
TOKENS = {
    "JARVIS_API_TOKEN": "full-test-caller-token-xxxxxxxxxxxxxxxxxxxxxxxx",
    "JARVIS_OWNER_TOKEN": "full-test-owner-token-yyyyyyyyyyyyyyyyyyyyyyyyy",
}
SERVE = (
    "python -m app.bootstrap && (python -m app.worker & exec python -m uvicorn "
    "app.main:create_app --factory --host 0.0.0.0 --port 8100 --no-access-log)"
)


def run(*command, **options):
    text = {"text": True, "encoding": "utf-8", "errors": "replace"}
    return subprocess.run(command, **{"capture_output": True, "cwd": ROOT, **text, **options})


def docker(*command, **options):
    return run("docker", *command, **options)


def campaign_running():
    """A paid campaign needs this computer; the tests would slow its tools down."""
    query = "select count(*) from workflows where status = 'running'"
    command = ("jarvisbusiness-postgres-1", "psql", "-U", "jarvis", "-d", "jarvis", "-Atc", query)
    return docker("exec", *command).stdout.strip() not in {"", "0"}


def clean():
    names = [f"{NAME}-db{part}" for part in range(PARTS + 1)]
    names += [f"{NAME}-{part}" for part in range(PARTS)] + [f"{NAME}-panel"]
    docker("rm", "-f", *names)
    docker("network", "rm", NAME)


def database(part):
    name = f"{NAME}-db{part}"
    user = ("-e", "POSTGRES_USER=jarvis_test", "-e", "POSTGRES_DB=jarvis_test")
    trust = ("-e", "POSTGRES_HOST_AUTH_METHOD=trust", "--tmpfs", "/var/lib/postgresql")
    docker("run", "-d", "--name", name, "--network", NAME, *user, *trust, "postgres:18.7-bookworm")
    for _ in range(60):
        # The first start listens only on a socket; TCP answers when the server is really ready.
        if not docker("exec", name, "pg_isready", "-h", "127.0.0.1").returncode:
            break
        time.sleep(1)
    return f"postgresql+psycopg://jarvis_test@{name}:5432/jarvis_test"


def last_lines(text):
    return [line.strip()[:200] for line in text.splitlines() if line.strip()][-3:]


def tests(part, ids):
    """One part with its own database. Returns the passed ids and {id: three lines}."""
    if not ids:
        return set(), {}
    url = f"JARVIS_TEST_DATABASE_URL={database(part)}"
    script = (
        "cat > /tmp/ids; pytest -q -p no:cacheprovider --tb=short --junitxml=/tmp/report.xml "
        "@/tmp/ids > /tmp/log 2>&1; cat /tmp/report.xml || cat /tmp/log"
    )
    limits = ("--rm", "-i", "--init", "--name", f"{NAME}-{part}", "--tmpfs", "/tmp:exec")
    command = ("run", *limits, "--network", NAME, "-e", url, IMAGE, "sh", "-c", script)
    output = docker(*command, input="\n".join(ids)).stdout
    docker("rm", "-f", f"{NAME}-db{part}")
    try:
        cases = list(ET.fromstring(output.encode()).iter("testcase"))
    except ET.ParseError:
        return set(), dict.fromkeys(ids, last_lines(output) or ["Brak wyniku testów"])
    passed, failed = set(), {}
    for case in cases:
        key = f"{case.get('classname', '').replace('.', '/')}.py::{case.get('name')}"
        problem = next(
            (case.find(tag) for tag in ("failure", "error") if case.find(tag) is not None), None
        )
        if problem is None:
            passed.add(key)
            continue
        text = problem.text or problem.get("message") or ""
        said = [line[1:].strip()[:200] for line in text.splitlines() if line.startswith("E ")]
        failed[key] = [line for line in said if line][:3] or last_lines(text)
    for key in set(ids) - passed - set(failed):
        failed[key] = ["Test nie został wykonany"]
    return passed - set(failed), failed


def browser():
    """The panel of this commit, in Mock mode, in a real desktop and mobile browser."""
    npx = shutil.which("npx")
    if not npx or not (ROOT / "frontend/node_modules").is_dir():
        return "Brak narzędzi: w katalogu frontend uruchom npm ci"
    values = {**TOKENS, "JARVIS_MODE": "MOCK", "JARVIS_DATABASE_URL": database(PARTS)}
    env = [word for key, value in values.items() for word in ("-e", f"{key}={value}")]
    where = ("--network", NAME, "-p", f"127.0.0.1:{PORT}:8100", "--tmpfs", "/tmp:exec", "--init")
    docker("run", "-d", "--name", f"{NAME}-panel", *where, *env, IMAGE, "sh", "-c", SERVE)
    probe = "import urllib.request as u; u.urlopen('http://127.0.0.1:8100/health/ready', timeout=3)"
    for _ in range(60):
        if not docker("exec", f"{NAME}-panel", "python", "-c", probe).returncode:
            break
        time.sleep(1)
    extra = {
        "JARVIS_E2E_URL": f"http://127.0.0.1:{PORT}",
        "JARVIS_E2E_TOKEN": TOKENS["JARVIS_API_TOKEN"],
        "JARVIS_E2E_OWNER_TOKEN": TOKENS["JARVIS_OWNER_TOKEN"],
    }
    result = run(
        npx,
        "playwright",
        "test",
        "--reporter=line",
        cwd=ROOT / "frontend",
        env={**os.environ, **extra},
    )
    return (
        None if not result.returncode else "\n    ".join(last_lines(result.stdout + result.stderr))
    )


def main(only):
    if campaign_running():
        sys.exit("Trwa kampania. Uruchom testy, gdy się skończy.")
    if run("git", "status", "--porcelain", "--untracked-files=no").stdout.strip():
        sys.exit("Są niezapisane zmiany. Najpierw zrób commit: testy dotyczą commita.")
    commit = run("git", "rev-parse", "HEAD").stdout.strip()
    REPORT.unlink(missing_ok=True)
    clean()
    print(f"Buduję obraz z commita {commit[:7]}...", flush=True)
    # An unpacked folder keeps the file modes of a normal build here, so prepared layers are reused.
    source = subprocess.run(["git", "archive", commit], cwd=ROOT, capture_output=True).stdout
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(fileobj=io.BytesIO(source)) as archive:
            archive.extractall(folder, filter="data")
        built = docker("build", "-q", "--target", "test", "-t", IMAGE, folder)
    if built.returncode:
        sys.exit("Obraz się nie zbudował:\n" + built.stderr[-1500:])
    folders = ("app", "tests", "scripts", "migrations")
    lint = "ruff check --no-cache -q {0} && ruff format --no-cache --check -q {0}".format(
        " ".join(folders)
    )
    style = docker("run", "--rm", IMAGE, "sh", "-c", lint)
    listing = docker(
        "run", "--rm", IMAGE, "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"
    )
    ids = [line for line in listing.stdout.splitlines() if "::" in line and only in line]
    if listing.returncode or not ids:
        sys.exit("Nie udało się wczytać testów:\n" + listing.stdout[-1500:])
    print(f"Uruchamiam {len(ids)} testów w {PARTS} częściach...", flush=True)
    docker("network", "create", NAME)
    try:
        with ThreadPoolExecutor(PARTS) as pool:
            parts = list(pool.map(lambda part: tests(part, ids[part::PARTS]), range(PARTS)))
        passed = set().union(*(done for done, _ in parts))
        failed = {key: text for _, wrong in parts for key, text in wrong.items()}
        print(f"Przeszło {len(passed)}, powtarzam osobno: {len(failed)}. Potem panel.", flush=True)
        # A loaded computer can delay the 3D tools; only a test that fails alone is a fault.
        again, failed = tests(0, sorted(failed))
        panel = None if only else browser()
    finally:
        clean()
    green = not failed and not style.returncode and not panel and not only
    lines = [
        f"Commit: {commit}",
        f"Wynik: {'ZIELONY' if green else 'NIEPEŁNY (wybrane testy)' if only else 'CZERWONY'}",
        f"Testy: przeszło {len(passed | again)} z {len(ids)}",
        f"Styl kodu: {'błędy' if style.returncode else 'OK'}",
        f"Panel w przeglądarce: {'pominięty' if only else 'OK' if not panel else 'błędy'}",
    ]
    if again:
        lines.append("Dopiero w powtórce: " + ", ".join(sorted(again)))
    if style.returncode:
        lines += ["", "Styl kodu:", *("    " + line for line in last_lines(style.stdout))]
    if panel:
        lines += ["", "Panel:", "    " + panel]
    for key, text in failed.items():
        file, test = key.split("::", 1)
        lines += ["", f"Test: {test}", f"Plik: {file}", *("    " + line for line in text)]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(REPORT.read_text(encoding="utf-8"))
    return 0 if green else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
