import asyncio

import pytest

from qmtl.services.dagmanager.alerts import AlertManager
from qmtl.services.dagmanager.monitor import (
    AckStatus,
    Monitor,
)


class FakeMetrics:
    def __init__(self, leader=False, disconnects=0):
        self.leader = leader
        self.disconnects = disconnects

    def neo4j_leader_is_null(self) -> bool:
        return self.leader

    def kafka_zookeeper_disconnects(self) -> int:
        return self.disconnects

    def queue_lag_seconds(self, topic: str) -> tuple[float, float]:
        return (0.0, 1.0)

    def diff_duration_ms_p95(self) -> float:
        return 0.0


class FakeCluster:
    def __init__(self):
        self.elected = 0

    def elect_leader(self) -> None:
        self.elected += 1


class FakeKafka:
    def __init__(self):
        self.retried = 0

    def retry(self) -> None:
        self.retried += 1


class FakeStream:
    def __init__(self, status=AckStatus.OK):
        self.resumed = 0
        self.status = status

    def ack_status(self) -> AckStatus:
        return self.status

    def resume_from_last_offset(self) -> None:
        self.resumed += 1


class FakePagerDuty:
    def __init__(self):
        self.sent = []

    async def send(
        self, msg: str, *, topic: str | None = None, node: str | None = None
    ) -> None:
        self.sent.append((msg, topic, node))


class FakeSlack:
    def __init__(self):
        self.sent = []

    async def send(
        self, msg: str, *, topic: str | None = None, node: str | None = None
    ) -> None:
        self.sent.append((msg, topic, node))


@pytest.mark.asyncio
async def test_monitor_triggers_recovery_and_alerts():
    metrics = FakeMetrics(leader=True, disconnects=1)
    cluster = FakeCluster()
    kafka = FakeKafka()
    stream = FakeStream(status=AckStatus.TIMEOUT)
    pd = FakePagerDuty()
    slack = FakeSlack()
    manager = AlertManager(pd, slack)
    monitor = Monitor(metrics, cluster, kafka, stream, manager)

    await monitor.check_once()

    assert cluster.elected == 1
    assert kafka.retried == 1
    assert stream.resumed == 1
    assert pd.sent == [("Neo4j leader down", None, None)]
    assert ("Kafka session lost", None, None) in slack.sent
    assert ("Diff stream stalled", None, None) in slack.sent


@pytest.mark.asyncio
async def test_monitor_gathers_alerts_concurrently():
    metrics = FakeMetrics(leader=True, disconnects=1)
    cluster = FakeCluster()
    kafka = FakeKafka()
    stream = FakeStream(status=AckStatus.TIMEOUT)
    expected_messages = {
        "Neo4j leader down",
        "Kafka session lost",
        "Diff stream stalled",
    }
    started_messages: set[str] = set()
    all_alerts_started = asyncio.Event()
    release_alerts = asyncio.Event()

    async def mark_started(msg: str) -> None:
        started_messages.add(msg)
        if started_messages == expected_messages:
            all_alerts_started.set()
        await release_alerts.wait()

    class SlowPagerDuty(FakePagerDuty):
        async def send(
            self, msg: str, *, topic: str | None = None, node: str | None = None
        ) -> None:  # type: ignore[override]
            assert cluster.elected == 1
            await mark_started(msg)
            await super().send(msg, topic=topic, node=node)

    class SlowSlack(FakeSlack):
        async def send(
            self, msg: str, *, topic: str | None = None, node: str | None = None
        ) -> None:  # type: ignore[override]
            if msg == "Kafka session lost":
                assert kafka.retried == 1
            elif msg == "Diff stream stalled":
                assert stream.resumed == 1
            await mark_started(msg)
            await super().send(msg, topic=topic, node=node)

    pd = SlowPagerDuty()
    slack = SlowSlack()
    manager = AlertManager(pd, slack)
    monitor = Monitor(metrics, cluster, kafka, stream, manager)

    monitor_task = asyncio.create_task(monitor.check_once())
    await asyncio.wait_for(all_alerts_started.wait(), timeout=1.0)
    assert not monitor_task.done()

    release_alerts.set()
    await asyncio.wait_for(monitor_task, timeout=1.0)

    assert pd.sent == [("Neo4j leader down", None, None)]
    assert slack.sent.count(("Kafka session lost", None, None)) == 1
    assert slack.sent.count(("Diff stream stalled", None, None)) == 1
