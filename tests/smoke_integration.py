"""Prueba de integración de Moltbook con contenedores Docker descartables."""

import argparse
import json
from pathlib import Path
import secrets
import subprocess
import time


def docker(*args, input=None, capture=False, check=True):
    return subprocess.run(
        ["docker", *map(str, args)],
        input=input,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
        check=check,
    )


def wait_for(label, probe, timeout=300):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if probe():
            return
        time.sleep(3)
    raise RuntimeError(f"{label} no quedó listo en {timeout} segundos.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default_repo = Path(__file__).resolve().parent.parent
    parser.add_argument("--repo", type=Path, default=default_repo, help="Ruta de la copia local.")
    args = parser.parse_args()
    repo = args.repo.resolve()
    integration = repo / "integration" / "4c_integracion.py"
    if not integration.is_file() or b"--reset-events" not in integration.read_bytes():
        parser.error("Indica con --repo una copia de Moltbook con el script actualizado.")
    docker("version", "--format", "{{.Server.Version}}")

    token = secrets.token_hex(4)
    prefix = f"moltbook-test-{token}"
    oracle, mongo, worker = (f"{prefix}-{role}" for role in ("oracle", "mongo", "python"))
    password = "Demo9" + secrets.token_hex(10)
    db = "moltbook_test"
    made_network = False
    containers = []

    def run_container(name, *options):
        containers.append(name)
        docker("run", "-d", "--name", name, "--network", prefix, *options)

    def mongo_eval(js, *, capture=False):
        return docker("exec", mongo, "mongosh", "--quiet", db, "--eval", js, capture=capture)

    def event_count():
        return int(mongo_eval("db.eventos.countDocuments()", capture=True).stdout.strip())

    try:
        docker("network", "create", prefix)
        made_network = True
        run_container(
            oracle, "-e", f"ORACLE_PASSWORD={password}", "-e", f"APP_USER={db}",
            "-e", f"APP_USER_PASSWORD={password}", "gvenzl/oracle-free:23-slim-faststart",
        )
        run_container(mongo, "mongo:8.0")
        run_container(worker, "python:3.12-slim", "sleep", "3600")
        docker("exec", worker, "python", "-m", "pip", "install", "oracledb", "pymongo")
        docker("cp", repo / "sql", f"{oracle}:/tmp/moltbook-sql")
        docker("cp", integration, f"{worker}:/tmp/4c_integracion.py")

        print("Esperando a Oracle y MongoDB...", flush=True)
        wait_for("Oracle", lambda: docker(
            "exec", oracle, "healthcheck.sh", capture=True, check=False
        ).returncode == 0)
        wait_for("MongoDB", lambda: docker(
            "exec", mongo, "mongosh", "--quiet", "--eval", "db.runCommand({ping:1})",
            capture=True, check=False,
        ).returncode == 0)

        steps = ["ddl/DDL.sql", "ddl/TRIGGERS.sql"]
        steps += [
            path.relative_to(repo / "sql").as_posix()
            for path in sorted((repo / "sql" / "procedures").glob("*.sql"))
        ]
        checks = [
            "SELECT name, type, line, position, text FROM user_errors WHERE attribute = 'ERROR';",
            "DECLARE n NUMBER;",
            "BEGIN",
            "  SELECT COUNT(*) INTO n FROM user_errors WHERE attribute = 'ERROR';",
            "  IF n > 0 THEN RAISE_APPLICATION_ERROR(-20000,'Errores de compilacion PL/SQL'); END IF;",
            "END;",
            "/",
            "@/tmp/moltbook-sql/dml/datos_prueba_moltbook.sql",
            "@/tmp/moltbook-sql/queries/moderation_history.sql",
            "EXIT SUCCESS",
        ]
        sqlplus = [
            "WHENEVER OSERROR EXIT FAILURE",
            "WHENEVER SQLERROR EXIT SQL.SQLCODE ROLLBACK",
            "SET DEFINE OFF",
            *(f"@/tmp/moltbook-sql/{path}" for path in steps),
            *checks,
        ]
        docker(
            "exec", "-i", "-e", "NLS_LANG=.AL32UTF8", oracle, "sqlplus", "-L", "-S",
            f"{db}/{password}@//localhost:1521/FREEPDB1",
            input=("\n".join(sqlplus) + "\n").encode(),
        )

        load = (
            "exec", "-e", f"ORACLE_DSN={oracle}:1521/FREEPDB1",
            "-e", f"ORACLE_USER={db}", "-e", f"ORACLE_PASS={password}",
            "-e", f"MONGO_URI=mongodb://{mongo}:27017", "-e", f"MONGO_DB={db}",
            worker, "python", "/tmp/4c_integracion.py",
        )
        docker(*load)
        count = event_count()
        expected = {
            "creacion_publicacion": 4, "creacion_comentario": 2,
            "voto": 3, "accion": 1, "decision": 2,
            "anomalia": 15, "metrica_ejecucion": 10, "interaccion_usuario": 3,
        }
        def verify_counts():
            result = mongo_eval(
                "print(JSON.stringify(Object.fromEntries(db.eventos.aggregate(["
                "{$group:{_id:'$tipo_evento', n:{$sum:1}}}"
                "]).toArray().map(x=>[x._id,x.n]))))", capture=True
            )
            actual = json.loads(result.stdout)
            if actual != expected:
                raise RuntimeError(f"Recuentos incorrectos: {actual}; esperados: {expected}")
        verify_counts()
        if count != sum(expected.values()):
            raise RuntimeError(f"Total incorrecto: {count}")
        second_run = docker(*load, capture=True, check=False)
        if second_run.returncode != 1 or b"--reset-events" not in second_run.stdout:
            print(second_run.stdout.decode(errors="replace"))
            raise RuntimeError("La segunda carga no se detuvo por la colección existente.")
        if event_count() != count:
            raise RuntimeError("La segunda carga modificó la cantidad de eventos.")
        docker(*load, "--reset-events")
        if event_count() != count:
            raise RuntimeError("La recreación de la colección cambió la cantidad de eventos.")

        verify_counts()

        for query in sorted((repo / "mongoDB" / "queries").glob("*.js")):
            # mongosh resuelve las llamadas a cursores de forma implícita.
            expression = " ".join(query.read_text(encoding="utf-8").strip().rstrip(";").splitlines())
            print(f"Ejecutando consulta: {query.name}", flush=True)
            result = mongo_eval(f"print(JSON.stringify({expression}.toArray()))", capture=True)
            rows = json.loads(result.stdout)
            expected_rows = {"5.1": 2, "5.2": 5, "5.3": 2}[query.name[:3]]
            if len(rows) != expected_rows:
                raise RuntimeError(f"{query.name}: {len(rows)} filas, esperadas {expected_rows}")
            print(f"Consulta comprobada: {query.name} ({len(rows)} filas)", flush=True)
        print(f"PRUEBA OK: {count} eventos, protección de la colección y reinicio explícito.", flush=True)
    finally:
        for name in reversed(containers):
            docker("rm", "-f", "-v", name, capture=True, check=False)
        if made_network:
            docker("network", "rm", prefix, capture=True, check=False)


if __name__ == "__main__":
    try:
        main()
    except FileNotFoundError as error:
        raise SystemExit(f"No se encontró un ejecutable o archivo necesario: {error.filename}") from None
    except subprocess.CalledProcessError as error:
        operation = error.cmd[1] if len(error.cmd) > 1 else "comando"
        raise SystemExit(f"Falló Docker ({operation}, código {error.returncode}).") from None
    except RuntimeError as error:
        raise SystemExit(str(error)) from None
