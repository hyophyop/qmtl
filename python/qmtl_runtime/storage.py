"""QuestDB WAL adapter. An INSERT receipt is not a history cursor."""

from __future__ import annotations

import http.client
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlencode

from .transport import Address, Failure, LIMIT, identifier, natural

DDL = """CREATE TABLE IF NOT EXISTS qmtl_quotes_v1 (
 ts TIMESTAMP, feed SYMBOL, seq_no LONG, t_ms LONG, bid_ticks LONG, ask_ticks LONG
) TIMESTAMP(ts) PARTITION BY DAY WAL DEDUP UPSERT KEYS(ts,feed,seq_no,bid_ticks,ask_ticks)"""
COLUMNS = "seq_no,t_ms,bid_ticks,ask_ticks"


def java_command(home: Path, db: Address) -> list[str]:
    if db.scheme != "http" or db.host != "127.0.0.1":
        raise Failure("invalid_configuration", stage="questdb_bind")
    jar = os.environ.get("QMTL_QUESTDB_JAR")
    module = Path(__file__).parent / "_bin" / "questdb.jar"
    if not jar and module.is_file():
        jar = str(module)
    if not jar:
        candidates = [
            Path(prefix) / "opt/questdb/libexec/questdb.jar"
            for prefix in ["/opt/homebrew", "/usr/local"]
        ]
        jar = next((str(p) for p in candidates if p.is_file()), "")
    java = os.environ.get("QMTL_JAVA")
    if not java:
        jvm = Path("/opt/homebrew/opt/openjdk/bin/java")
        java = str(jvm) if jvm.is_file() else shutil.which("java")
    if not jar or not Path(jar).is_file() or not java:
        raise Failure("questdb_tools_missing", stage="questdb_start")
    return [
        java,
        "-Xms32m",
        "-Xmx256m",
        "-XX:ActiveProcessorCount=3",
        "--enable-native-access=io.questdb",
        "--sun-misc-unsafe-memory-access=allow",
        *(
            f"--add-opens=java.base/{m}=io.questdb"
            for m in ("java.lang", "java.lang.reflect", "java.nio", "java.time.zone")
        ),
        "-p",
        jar,
        "-m",
        "io.questdb/io.questdb.ServerMain",
        "-d",
        str(home),
    ]


def start_questdb(root: Path, addr: Address) -> subprocess.Popen:
    command = java_command(root, addr)
    conf = root / "conf"
    conf.mkdir(parents=True, exist_ok=True)
    # Owned private directory and loopback only. Never inherit a user's QuestDB
    # endpoint overrides, default data directory or background service.
    (conf / "server.conf").write_text(
        f"http.net.bind.to=127.0.0.1:{addr.port}\n"
        "http.min.enabled=false\npg.enabled=false\nline.tcp.enabled=false\n"
        "line.udp.enabled=false\nline.http.enabled=false\ntelemetry.enabled=false\n"
        "shared.worker.count=2\nwal.apply.worker.count=1\n"
    )
    with (root / "console.log").open("ab") as log:
        try:
            return subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                cwd=root,
                start_new_session=True,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k in ("HOME", "PATH", "TMPDIR", "JAVA_HOME", "LANG")
                },
            )
        except OSError:
            raise Failure("questdb_tools_missing", stage="questdb_start") from None


@dataclass(frozen=True, slots=True)
class Quest:
    address: Address

    def _exec(self, sql: str) -> dict:
        conn = self.address.connect(2)
        try:
            conn.request("GET", "/exec?" + urlencode({"query": sql, "limit": 4097}))
            response = conn.getresponse()
            raw = response.read(LIMIT + 1)
            if response.status != 200 or len(raw) > LIMIT:
                raise Failure("storage_unavailable", stage="questdb")
            obj = json.loads(raw)
            if not isinstance(obj, dict) or "error" in obj:
                raise Failure("storage_unavailable", stage="questdb")
            return obj
        except (OSError, http.client.HTTPException, ValueError):
            raise Failure("storage_unavailable", stage="questdb") from None
        finally:
            conn.close()

    def prepare(self) -> None:
        self._exec(DDL)
        self.check()

    def check(self) -> None:
        reply = self._exec(f"SELECT {COLUMNS} FROM qmtl_quotes_v1 LIMIT 0")
        if [(c["name"], c["type"]) for c in reply.get("columns", [])] != [
            (c, "LONG") for c in COLUMNS.split(",")
        ]:
            raise Failure("storage_unavailable", stage="questdb_schema")

    def append(self, feed: str, rows: list[list[int]]) -> None:
        # This adapter admits the bounded synthetic feed only. No SQL fragment
        # from a strategy reaches QuestDB. Keep distinct conflicting prices.
        key = identifier(feed)

        def tuple_sql(row: list[int]) -> str:
            if len(row) != 4:
                raise Failure("invalid_quote")
            n, ms, bid, ask = map(natural, row)
            if ms > (2**63 - 1) // 1000 or n == 0 or ask < bid:
                raise Failure("invalid_quote")
            return f"({ms * 1000},'{key}',{n},{ms},{bid},{ask})"

        for offset in range(0, len(rows), 32):
            values = ",".join(map(tuple_sql, rows[offset : offset + 32]))
            self._exec("INSERT INTO qmtl_quotes_v1 VALUES " + values)

    def history(self, feed: str) -> list[list[int]]:
        key = identifier(feed)
        result = self._exec(f"SELECT {COLUMNS} FROM qmtl_quotes_v1 WHERE feed='{key}' ORDER BY seq_no")
        rows = result.get("dataset")
        if not isinstance(rows, list) or len(rows) > 4096:
            raise Failure("storage_unavailable", stage="questdb_query")
        return rows
