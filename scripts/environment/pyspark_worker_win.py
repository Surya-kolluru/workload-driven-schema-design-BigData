"""Windows CPython 3.12 worker launcher for PySpark 3.5.8.

Proven workaround for the Windows CPython 3.12 `python -m pyspark.worker`
early-EOF issue (see artifacts/environment/environment_report.md for exact
diagnosis and A/B test evidence). Wraps `local_connect_and_auth` and `main`
while writing minimal lifecycle markers to runtime/logs/spark_worker_trace.log
so the Windows C-runtime / socket handshake completes deterministically.
"""
import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRACE_LOG = ROOT / "runtime" / "logs" / "spark_worker_trace.log"


def _mark(msg: str) -> None:
    try:
        TRACE_LOG.parent.mkdir(parents=True, exist_ok=True)
        with TRACE_LOG.open("a", encoding="utf-8") as fh:
            fh.write(f"{os.getpid()}:{msg}\n")
    except OSError:
        pass


if __name__ == "__main__":
    _mark("start")
    try:
        if len(sys.argv) >= 3 and sys.argv[1] == "-m" and sys.argv[2] == "pyspark.worker":
            import pyspark.worker as _pw

            _orig_connect = _pw.local_connect_and_auth
            _orig_main = _pw.main

            def _wrapped_connect(port: int, secret: str):
                conn = _orig_connect(port, secret)
                _mark("connected")
                return conn

            def _wrapped_main(infile, outfile):
                _mark("main_enter")
                res = _orig_main(infile, outfile)
                _mark("main_exit")
                return res

            _pw.local_connect_and_auth = _wrapped_connect
            _pw.main = _wrapped_main

            java_port = int(os.environ["PYTHON_WORKER_FACTORY_PORT"])
            auth_secret = os.environ["PYTHON_WORKER_FACTORY_SECRET"]
            sock_file, _ = _pw.local_connect_and_auth(java_port, auth_secret)
            _pw.write_int(os.getpid(), sock_file)
            sock_file.flush()
            _mark("pid_sent")
            _pw.main(sock_file, sock_file)
        elif len(sys.argv) >= 3 and sys.argv[1] == "-m":
            import runpy

            sys.argv = sys.argv[2:]
            runpy.run_module(sys.argv[0], run_name="__main__")
    except BaseException:
        _mark("EXC:" + traceback.format_exc().replace("\n", " | "))
        raise
