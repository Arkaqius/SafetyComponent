"""Exercise immutable publication on owned PostgreSQL and SeaweedFS services.

T023 authors executable contracts for F005-SW-005/006. Missing publication
implementation fails inside each test call; collection and real fixture setup
remain independently executable. Search/filter service acceptance is downstream.
"""

from __future__ import annotations

import hashlib
import importlib
import json
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Lock
from types import ModuleType
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from botocore.exceptions import ClientError
from fixtures.clock import InjectedFault
from fixtures.services import ServiceStack
from sqlalchemy import Engine

from workflow_platform.domain.models import ArtifactReference
from workflow_platform.persistence import models as m
from workflow_platform.persistence.session import create_engine

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]
EVIDENCE = BACKEND.parents[1] / ".beads/evidence/sc-sk0f74c950c8818cf9b8a2"
CONTENT = b"Synthetic publication\x00\xff\nwith exact bytes."


@dataclass
class Infrastructure:
    """Retain real connection factories, never application replacement state."""

    stack: ServiceStack
    engine: Engine


@pytest.fixture(scope="module")
def infrastructure(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Infrastructure]:
    """Migrate owned PostgreSQL; preserve cleanup evidence after any failure."""
    stack = ServiceStack(tmp_path_factory.mktemp("publication") / "services")
    try:
        with stack:
            engine = create_engine(stack.application_dsn)
            try:
                assert engine.dialect.name == "postgresql"
                config = Config(str(BACKEND / "alembic.ini"))
                config.set_main_option("script_location", str(BACKEND / "migrations"))
                with engine.begin() as connection:
                    config.attributes["connection"] = connection
                    command.upgrade(config, "head")
                yield Infrastructure(stack, engine)
            finally:
                engine.dispose()
    finally:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / f"services-{stack.run_id}.json").write_text(
            json.dumps(stack.evidence, indent=2), encoding="utf-8"
        )


@dataclass
class Publication:
    """Provide independent lineage and a bucket per synthetic publication case."""

    infrastructure: Infrastructure
    bucket: str
    arguments: dict[str, Any]

    def rows(self) -> list[dict[str, Any]]:
        """Read durable catalog state through an independent connection."""
        with self.infrastructure.engine.connect() as connection:
            return [
                dict(row)
                for row in connection.execute(
                    sa.select(m.artifacts).where(
                        m.artifacts.c.project_id == self.arguments["project_id"]
                    )
                ).mappings()
            ]

    def objects(self) -> list[str]:
        """List only this case's owned bucket for duplicate-object assertions."""
        response = self.infrastructure.stack.s3_client().list_objects_v2(
            Bucket=self.bucket
        )
        return [entry["Key"] for entry in response.get("Contents", [])]


def _seed(engine: Engine) -> dict[str, Any]:
    """Seed real parent records without invoking unrelated future run services."""
    project_id, run_id, revision_id, task_id = (uuid4() for _ in range(4))
    template = hashlib.sha256(str(run_id).encode()).hexdigest()
    now = datetime.now(UTC)
    with engine.begin() as connection:
        connection.execute(m.projects.insert().values(
            id=project_id, name="publication fixture", created_at=now
        ))
        connection.execute(m.template_versions.insert().values(
            template_id=str(run_id), version_sha256=template, schema_version=1,
            display_name="Synthetic publication", parameter_schema={}, manifest={}
        ))
        connection.execute(m.runs.insert().values(
            id=run_id, project_id=project_id, template_id=str(run_id),
            template_version=template, state="RUNNING", current_revision_id=None,
            state_version=1, cancel_requested_at=None, created_at=now
        ))
        connection.execute(m.revisions.insert().values(
            id=revision_id, run_id=run_id, sequence=1, parent_revision_id=None,
            correction_decision_id=None, correction_instructions="",
            scope="Synthetic publication", parameters={}, input_artifact_refs=[],
            input_binding_sha256=template, tool_snapshot={}, created_at=now
        ))
        connection.execute(m.runs.update().where(m.runs.c.id == run_id).values(
            current_revision_id=revision_id
        ))
        connection.execute(m.tasks.insert().values(
            id=task_id, revision_id=revision_id, stage_key="publish",
            task_key="publish", state="RUNNING", completed_result_id=None,
            retry_policy={"total_attempts": 2, "retry_delay_seconds": 0,
                          "timeout_seconds": 600}
        ))
        connection.execute(m.attempts.insert().values(
            id=uuid4(), task_id=task_id, number=1, state="RUNNING",
            started_at=now, deadline_at=now + timedelta(seconds=600),
            finished_at=None, fencing_token=1,
            lease_until=now + timedelta(seconds=600), exit_detail=None
        ))
    return dict(
        project_id=project_id, run_id=run_id, revision_id=revision_id,
        task_id=task_id, output_slot="report", content=CONTENT,
        media_type="application/octet-stream", artifact_type="report",
        tags=["zeta", "publication", "zeta"],
        producer={"adapter": "synthetic", "contract_version": 1,
                  "template_version": template}
    )


@pytest.fixture
def publication(infrastructure: Infrastructure) -> Publication:
    """Keep every test isolated while retaining one owned real service stack."""
    bucket = f"publication-{uuid4().hex}"
    infrastructure.stack.s3_client().create_bucket(Bucket=bucket)
    return Publication(infrastructure, bucket, _seed(infrastructure.engine))


def _product() -> ModuleType:
    """Import the real T024 implementation only during test execution."""
    return importlib.import_module("workflow_platform.application.publication")


def _publisher(case: Publication, product: ModuleType, *, client: Any = None,
               engine: Engine | None = None) -> Any:
    return product.ArtifactPublisher(
        engine=engine if engine is not None else case.infrastructure.engine,
        s3_client=(client if client is not None
                   else case.infrastructure.stack.s3_client()),
        bucket=case.bucket,
    )


class StorageProbe:
    """Observe and interrupt real S3 IO without substituting storage outcomes."""

    def __init__(self, client: Any, boundary: str = "") -> None:
        """Wrap only this case's real authenticated client."""
        self.client = client
        self.boundary = boundary
        self.puts: list[dict[str, Any]] = []
        self.reads: list[bytes] = []
        self.hits: list[str] = []
        self.lock = Lock()

    def hit(self, boundary: str) -> None:
        """Raise once at an actual IO boundary, preserving prior effects."""
        with self.lock:
            self.hits.append(boundary)
            if self.boundary == boundary:
                self.boundary = ""
                raise InjectedFault(boundary)

    def put_object(self, **kwargs: Any) -> Any:
        """Forward real conditional writes and record their declared condition."""
        self.hit("before_put")
        with self.lock:
            self.puts.append(dict(kwargs))
        result = self.client.put_object(**kwargs)
        self.hit("after_put")
        return result

    def get_object(self, **kwargs: Any) -> Any:
        """Forward real retrieval and observe the actual consumed object body."""
        self.hit("before_get")
        response = self.client.get_object(**kwargs)
        response["Body"] = ObservedBody(response["Body"], self)
        return response

    def __getattr__(self, name: str) -> Any:
        """Forward other genuine client methods and metadata unchanged."""
        return getattr(self.client, name)


class ObservedBody:
    """Retain real S3 reads; a simulated crash occurs after actual consumption."""

    def __init__(self, body: Any, probe: StorageProbe) -> None:
        """Wrap the actual streaming response, not synthesized object bytes."""
        self.body = body
        self.probe = probe

    def read(self, *args: Any, **kwargs: Any) -> bytes:
        """Capture real retrieved bytes before optional response-loss injection."""
        data: bytes = self.body.read(*args, **kwargs)
        self.probe.reads.append(data)
        self.probe.hit("after_read")
        return data

    def iter_chunks(self, chunk_size: int = 1024) -> Iterator[bytes]:
        """Observe streaming consumers through the same actual read boundary."""
        while chunk := self.read(chunk_size):
            yield chunk

    def __iter__(self) -> Iterator[bytes]:
        """Preserve streaming iteration through observable real reads."""
        return self.iter_chunks()

    def __enter__(self) -> ObservedBody:
        """Allow the caller to close its real response with a context manager."""
        return self

    def __exit__(self, *_: object) -> None:
        """Close the actual body on success and interruption alike."""
        self.body.close()

    def __getattr__(self, name: str) -> Any:
        """Preserve normal stream capabilities for the product implementation."""
        return getattr(self.body, name)


def _assert_complete(case: Publication, reference: ArtifactReference) -> dict[str, Any]:
    rows = case.rows()
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == reference.id
    assert row["sha256"] == reference.sha256 == hashlib.sha256(CONTENT).hexdigest()
    assert row["size_bytes"] == reference.size_bytes == len(CONTENT)
    assert row["publication_state"] == "PUBLISHED"
    for key in ("project_id", "run_id", "revision_id", "task_id", "output_slot",
                "media_type", "producer"):
        assert row[key] == case.arguments[key]
    assert row["type"] == case.arguments["artifact_type"]
    assert row["tags"] == ["publication", "zeta"]
    assert str(reference.id) in row["object_key"]
    assert reference.sha256 in row["object_key"]
    client = case.infrastructure.stack.s3_client()
    response = client.get_object(Bucket=case.bucket, Key=row["object_key"])
    try:
        assert response["Body"].read() == CONTENT
    finally:
        response["Body"].close()
    assert case.objects() == [row["object_key"]]
    return row


def test_F005_SW_005_real_s3_conditional_create_has_one_winner(
    publication: Publication,
) -> None:
    """F005-SW-005 qualifies concurrent conditional writes on actual SeaweedFS.

    @relation(F005-SW-005, scope=function, role=Test)
    """
    barrier = Barrier(2)
    key = "conditional-capability"
    payloads = (b"writer one", b"writer two")

    def write(payload: bytes) -> tuple[str, bytes]:
        client = publication.infrastructure.stack.s3_client()
        barrier.wait(timeout=15)
        try:
            client.put_object(Bucket=publication.bucket, Key=key,
                              Body=payload, IfNoneMatch="*")
            return "created", payload
        except ClientError as error:
            assert error.response["ResponseMetadata"]["HTTPStatusCode"] == 412
            return "conflict", payload

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(write, payloads))
    assert sorted(status for status, _ in outcomes) == ["conflict", "created"]
    winner = next(payload for status, payload in outcomes if status == "created")
    client = publication.infrastructure.stack.s3_client()
    response = client.get_object(Bucket=publication.bucket, Key=key)
    try:
        actual = response["Body"].read()
        assert actual == winner
        assert hashlib.sha256(actual).hexdigest() == hashlib.sha256(winner).hexdigest()
        assert len(actual) == len(winner)
    finally:
        response["Body"].close()
    with pytest.raises(ClientError) as rejected:
        client.put_object(Bucket=publication.bucket, Key=key,
                          Body=b"late writer", IfNoneMatch="*")
    assert rejected.value.response["ResponseMetadata"]["HTTPStatusCode"] == 412
    assert publication.objects() == [key]


def test_F005_SW_005_F005_SW_006_publish_replay_preserves_identity_and_metadata(
    publication: Publication,
) -> None:
    """F005-SW-005/006 publish actual bytes and replay through a new DB engine.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    probe = StorageProbe(publication.infrastructure.stack.s3_client())
    publisher = _publisher(publication, product, client=probe)
    reference = publisher.publish(**publication.arguments)
    assert isinstance(reference, ArtifactReference)
    original = _assert_complete(publication, reference)
    assert probe.puts and all(put.get("IfNoneMatch") == "*" for put in probe.puts)
    assert CONTENT in b"".join(probe.reads)
    assert publisher.retrieve(reference.id) == CONTENT
    # A subsequent bounded execution attempt cannot create a new logical slot.
    with publication.infrastructure.engine.begin() as connection:
        attempt = dict(connection.execute(sa.select(m.attempts).where(
            m.attempts.c.task_id == publication.arguments["task_id"]
        )).mappings().one())
        connection.execute(m.attempts.update().where(
            m.attempts.c.id == attempt["id"]
        ).values(state="FAILED", finished_at=datetime.now(UTC)))
        attempt.update(id=uuid4(), number=2, fencing_token=2,
                       state="RUNNING", finished_at=None)
        connection.execute(m.attempts.insert().values(**attempt))
    engine = create_engine(publication.infrastructure.stack.application_dsn)
    try:
        replay = _publisher(publication, product, engine=engine).publish(
            **{**publication.arguments, "tags": ["publication", "zeta"]}
        )
        assert replay == reference
    finally:
        engine.dispose()
    assert publication.rows() == [original]


@pytest.mark.parametrize("change", [
    {"content": b"changed bytes"}, {"media_type": "text/plain"},
    {"artifact_type": "different"}, {"tags": ["different"]},
    {"producer": {"adapter": "forged"}},
])
def test_F005_SW_005_F005_SW_006_conflicting_publication_cannot_mutate(
    publication: Publication, change: dict[str, Any],
) -> None:
    """F005-SW-005/006 retain every original field when bytes or metadata change.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    publisher = _publisher(publication, product)
    reference = publisher.publish(**publication.arguments)
    original = _assert_complete(publication, reference)
    with pytest.raises(product.PublicationConflict):
        publisher.publish(**{**publication.arguments, **change})
    assert _assert_complete(publication, reference) == original
    assert publisher.retrieve(reference.id) == CONTENT


@pytest.mark.parametrize("different", [False, True])
def test_F005_SW_005_F005_SW_006_concurrent_publishers_share_one_reservation(
    publication: Publication, different: bool,
) -> None:
    """F005-SW-005/006 race independent clients against actual PG uniqueness/S3.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    barrier = Barrier(2)

    def publish(index: int) -> tuple[str, Any]:
        engine = create_engine(publication.infrastructure.stack.application_dsn)
        try:
            publisher = _publisher(publication, product, engine=engine)
            barrier.wait(timeout=15)
            arguments = dict(publication.arguments)
            if different and index == 1:
                arguments["producer"] = {"adapter": "competing"}
            try:
                return "published", publisher.publish(**arguments)
            except product.PublicationConflict:
                return "conflict", None
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as executor:
        outcomes = list(executor.map(publish, range(2)))
    references = [value for status, value in outcomes if status == "published"]
    assert len(references) == (1 if different else 2)
    assert len({reference.id for reference in references}) == 1
    assert len(publication.rows()) == len(publication.objects()) == 1
    row = publication.rows()[0]
    assert row["publication_state"] == "PUBLISHED"
    assert row["sha256"] == hashlib.sha256(CONTENT).hexdigest()
    assert _publisher(publication, product).retrieve(references[0].id) == CONTENT


@pytest.mark.parametrize("damage", ["same_length", "short", "missing"])
def test_F005_SW_005_retrieval_rejects_actual_corruption(
    publication: Publication, damage: str,
) -> None:
    """F005-SW-005 refuses corrupted object bytes despite unchanged catalog data.

    @relation(F005-SW-005, scope=function, role=Test)
    """
    product = _product()
    publisher = _publisher(publication, product)
    reference = publisher.publish(**publication.arguments)
    original = _assert_complete(publication, reference)
    client = publication.infrastructure.stack.s3_client()
    if damage == "missing":
        client.delete_object(Bucket=publication.bucket, Key=original["object_key"])
    else:
        body = b"x" * (len(CONTENT) if damage == "same_length" else len(CONTENT) - 1)
        # Administrative fault injection in owned storage; never a product route.
        client.put_object(
            Bucket=publication.bucket, Key=original["object_key"], Body=body
        )
    with pytest.raises(product.PublicationIntegrityError):
        publisher.retrieve(reference.id)
    assert publication.rows() == [original]


@pytest.mark.parametrize("damage", ["same_length", "short"])
def test_F005_SW_005_F005_SW_006_new_write_is_verified_before_publication(
    publication: Publication, damage: str,
) -> None:
    """F005-SW-005/006 reject real corruption between successful PUT and GET.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    corrupt = b"x" * (len(CONTENT) if damage == "same_length" else len(CONTENT) - 1)

    class CorruptingStore(StorageProbe):
        """Inject administrative corruption into this owned bucket after real PUT."""

        def put_object(self, **kwargs: Any) -> Any:
            """Return the original PUT response while independently damaging storage."""
            response = super().put_object(**kwargs)
            self.client.put_object(
                Bucket=kwargs["Bucket"], Key=kwargs["Key"], Body=corrupt
            )
            return response

    store = CorruptingStore(publication.infrastructure.stack.s3_client())
    publisher = _publisher(publication, product, client=store)
    with pytest.raises(product.PublicationIntegrityError):
        publisher.publish(**publication.arguments)
    assert corrupt in b"".join(store.reads)
    assert len(publication.rows()) == 1
    assert publication.rows()[0]["publication_state"] != "PUBLISHED"
    assert publication.rows()[0]["sha256"] == hashlib.sha256(CONTENT).hexdigest()
    with pytest.raises(product.PublicationIntegrityError):
        publisher.retrieve(publication.rows()[0]["id"])


@pytest.mark.parametrize("damage", ["same_length", "short"])
def test_F005_SW_006_existing_object_requires_body_digest_and_length(
    publication: Publication, damage: str,
) -> None:
    """F005-SW-006 checks preexisting bytes rather than trusting ETag or HEAD.

    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    probe = StorageProbe(publication.infrastructure.stack.s3_client(), "before_put")
    with pytest.raises(InjectedFault):
        _publisher(publication, product, client=probe).publish(**publication.arguments)
    reservation = publication.rows()[0]
    assert reservation["publication_state"] == "RESERVED"
    client = publication.infrastructure.stack.s3_client()
    corrupt = b"x" * (len(CONTENT) if damage == "same_length" else len(CONTENT) - 1)
    client.put_object(Bucket=publication.bucket, Key=reservation["object_key"],
                      Body=corrupt, IfNoneMatch="*")
    observer = StorageProbe(publication.infrastructure.stack.s3_client())
    with pytest.raises(product.PublicationIntegrityError):
        _publisher(publication, product, client=observer).publish(
            **publication.arguments
        )
    assert b"".join(observer.reads) == corrupt
    assert publication.rows() == [reservation]
    assert observer.puts and all(put.get("IfNoneMatch") == "*" for put in observer.puts)
    response = client.get_object(
        Bucket=publication.bucket, Key=reservation["object_key"]
    )
    try:
        assert response["Body"].read() == corrupt
    finally:
        response["Body"].close()


@pytest.mark.parametrize("boundary", [
    "before_reservation_commit", "before_put", "after_put", "before_get",
    "after_read", "before_catalog", "before_catalog_commit", "lost_response",
])
def test_F005_SW_006_crash_replay_uses_original_reservation(
    publication: Publication, boundary: str,
) -> None:
    """F005-SW-006 recovers real partial store effects after a fresh connection.

    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    engine = publication.infrastructure.engine
    probe = StorageProbe(publication.infrastructure.stack.s3_client(), boundary)
    hits: list[str] = []

    def before_cursor_execute(
        connection: Any, cursor: Any, statement: str, parameters: Any,
        context: Any, executemany: bool,
    ) -> None:
        lowered = statement.lower().lstrip()
        values = (list(parameters.values())
                  if isinstance(parameters, dict) else parameters)
        if "artifacts" not in lowered:
            return
        if lowered.startswith("insert"):
            connection.info["publication_insert"] = True
        if (lowered.startswith("update")
                and ("PUBLISHED" in values or "'PUBLISHED'" in statement.upper())):
            connection.info["publication_catalog"] = True
            if boundary == "before_catalog":
                hits.append(boundary)
                raise InjectedFault(boundary)

    def commit(connection: Any) -> None:
        inserted = connection.info.pop("publication_insert", False)
        catalog = connection.info.pop("publication_catalog", False)
        if ((inserted and boundary == "before_reservation_commit")
                or (catalog and boundary == "before_catalog_commit")):
            hits.append(boundary)
            raise InjectedFault(boundary)

    sa.event.listen(engine, "before_cursor_execute", before_cursor_execute)
    sa.event.listen(engine, "commit", commit)
    try:
        with pytest.raises(InjectedFault):
            _publisher(publication, product, client=probe).publish(
                **publication.arguments
            )
            if boundary == "lost_response":
                # The caller loses the completed response after durable publication.
                hits.append(boundary)
                raise InjectedFault(boundary)
    finally:
        sa.event.remove(engine, "before_cursor_execute", before_cursor_execute)
        sa.event.remove(engine, "commit", commit)
        # A failed transaction must not leave fixture annotations on pooled connections.
        engine.dispose()
    assert boundary in hits + probe.hits
    interrupted = publication.rows()
    if boundary == "before_reservation_commit":
        assert interrupted == []
        assert publication.objects() == []
    else:
        assert len(interrupted) == 1
        if boundary == "lost_response":
            assert interrupted[0]["publication_state"] == "PUBLISHED"
        else:
            assert interrupted[0]["publication_state"] in {
                "RESERVED", "CONTENT_VERIFIED"
            }
            with pytest.raises(product.PublicationIntegrityError):
                _publisher(publication, product).retrieve(interrupted[0]["id"])
        if boundary in {"before_put"}:
            assert publication.objects() == []
        else:
            assert publication.objects() == [interrupted[0]["object_key"]]
        # Even an invisible reservation cannot change its expected bytes/metadata.
        with pytest.raises(product.PublicationConflict):
            _publisher(publication, product).publish(
                **{**publication.arguments, "content": b"conflicting retry"}
            )
        assert publication.rows() == interrupted
    fresh_engine = create_engine(publication.infrastructure.stack.application_dsn)
    observer = StorageProbe(publication.infrastructure.stack.s3_client())
    try:
        recovered = _publisher(
            publication, product, engine=fresh_engine, client=observer
        )
        reference = recovered.publish(**publication.arguments)
        if boundary != "lost_response":
            assert CONTENT in b"".join(observer.reads)
        _assert_complete(publication, reference)
        if interrupted:
            assert reference.id == interrupted[0]["id"]
        assert recovered.retrieve(reference.id) == CONTENT
        assert recovered.publish(**publication.arguments) == reference
    finally:
        fresh_engine.dispose()


def test_F005_SW_005_F005_SW_006_new_slot_revision_and_project_are_distinct(
    publication: Publication,
) -> None:
    """F005-SW-005/006 preserve lineage when identical bytes have distinct owners.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    publisher = _publisher(publication, product)
    original = publisher.publish(**publication.arguments)
    other_slot = publisher.publish(
        **{**publication.arguments, "output_slot": "diagnostic"}
    )
    other_task_id = uuid4()
    with publication.infrastructure.engine.begin() as connection:
        sibling = dict(connection.execute(sa.select(m.tasks).where(
            m.tasks.c.id == publication.arguments["task_id"]
        )).mappings().one())
        sibling.update(id=other_task_id, task_key="second-publisher")
        connection.execute(m.tasks.insert().values(**sibling))
    other_task = publisher.publish(
        **{**publication.arguments, "task_id": other_task_id}
    )
    arguments = dict(publication.arguments)
    old_revision = arguments["revision_id"]
    arguments["revision_id"], arguments["task_id"] = uuid4(), uuid4()
    with publication.infrastructure.engine.begin() as connection:
        revision = dict(connection.execute(sa.select(m.revisions).where(
            m.revisions.c.id == old_revision
        )).mappings().one())
        revision.update(id=arguments["revision_id"], sequence=2,
                        parent_revision_id=old_revision)
        connection.execute(m.revisions.insert().values(**revision))
        connection.execute(m.runs.update().where(
            m.runs.c.id == arguments["run_id"]
        ).values(current_revision_id=arguments["revision_id"]))
        task = dict(connection.execute(sa.select(m.tasks).where(
            m.tasks.c.id == publication.arguments["task_id"]
        )).mappings().one())
        task.update(id=arguments["task_id"], revision_id=arguments["revision_id"])
        connection.execute(m.tasks.insert().values(**task))
    corrected = publisher.publish(**arguments)
    other_project = _seed(publication.infrastructure.engine)
    distinct_project = publisher.publish(**other_project)
    references = (original, other_slot, other_task, corrected, distinct_project)
    assert len({reference.id for reference in references}) == 5
    assert {reference.sha256 for reference in references} == {
        hashlib.sha256(CONTENT).hexdigest()
    }
    assert len(publication.objects()) == 5
    for reference in references:
        assert publisher.retrieve(reference.id) == CONTENT
    rows = publication.rows()
    assert len(rows) == len({row["logical_key"] for row in rows}) == 4
    historical = next(row for row in rows if row["id"] == original.id)
    assert historical["revision_id"] == old_revision
    assert historical["producer"] == publication.arguments["producer"]


@pytest.mark.parametrize("foreign_field", [
    "project_id", "run_id", "revision_id", "task_id",
])
def test_F005_SW_005_F005_SW_006_mixed_lineage_cannot_create_publication(
    publication: Publication, foreign_field: str,
) -> None:
    """F005-SW-005/006 refuse metadata that mixes unrelated owner identities.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    foreign = _seed(publication.infrastructure.engine)
    with pytest.raises(product.PublicationConflict):
        _publisher(publication, product).publish(**{
            **publication.arguments, foreign_field: foreign[foreign_field]
        })
    with publication.infrastructure.engine.connect() as connection:
        rows = connection.execute(sa.select(m.artifacts).where(
            m.artifacts.c.project_id.in_([
                publication.arguments["project_id"], foreign["project_id"]
            ])
        )).all()
    assert rows == []
    assert publication.objects() == []


def test_F005_SW_006_retrieve_unknown_identity_has_no_content(
    publication: Publication,
) -> None:
    """F005-SW-006 refuses unknown identities without materializing catalog rows.

    @relation(F005-SW-006, scope=function, role=Test)
    """
    product = _product()
    with pytest.raises(product.PublicationIntegrityError):
        _publisher(publication, product).retrieve(uuid4())
    assert publication.rows() == []
    assert publication.objects() == []
