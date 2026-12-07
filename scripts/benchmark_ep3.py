"""Benchmark repetible del flujo de reglas; no usa servicios LLM externos."""
import argparse
import json
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

from agent.core import planificar_local
from agent.memory import semantic
from config import settings


def run(repetitions: int) -> dict:
    durations = []
    source_db = settings.DB_PATH
    original_db = settings.DB_PATH
    original_register = semantic.registrar_caso
    with tempfile.TemporaryDirectory(prefix="stock-agent-benchmark-") as temp_dir:
        test_db = Path(temp_dir) / "benchmark.db"
        semantic.registrar_caso = lambda *_args, **_kwargs: None
        try:
            for _ in range(repetitions):
                with sqlite3.connect(source_db.as_uri() + "?mode=ro", uri=True) as src, sqlite3.connect(test_db) as dst:
                    src.backup(dst)
                src.close()
                dst.close()
                settings.DB_PATH = test_db
                started = time.perf_counter()
                result = planificar_local(15, "2026-11-20", ignorar_frecuencia=True)
                if not result.get("ok"):
                    raise RuntimeError(result)
                durations.append((time.perf_counter() - started) * 1000)
        finally:
            settings.DB_PATH = original_db
            semantic.registrar_caso = original_register
    return {
        "repetitions": repetitions,
        "min_ms": round(min(durations), 2),
        "median_ms": round(statistics.median(durations), 2),
        "max_ms": round(max(durations), 2),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repetitions", type=int, default=3, choices=range(1, 101))
    args = parser.parse_args()
    print(json.dumps(run(args.repetitions), ensure_ascii=False))
