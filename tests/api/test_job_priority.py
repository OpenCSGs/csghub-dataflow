import unittest
from datetime import datetime, timedelta
from unittest import mock

from data_server.datasource.DatasourceModels import CollectionTask, DataSource
from data_server.datasource.schemas import DataSourceCreate
from data_server.formatify.FormatifyModels import DataFormatTask
from data_server.formatify.schemas import DataFormatTaskRequest
from data_server.job.JobModels import Job
from data_server.logic.models import Tool
from data_server.logic.utils import exclude_fields_config
from data_server.schemas.responses import ShowJob
from data_server.utils.csghub_client import (
    build_csghub_payload,
    parse_platform_job_query_response,
)
from data_server.utils.csghub_status_sync import (
    sync_csghub_main_task_status,
    sync_csghub_main_task_status_by_query,
)


class _FakeQuery:
    def __init__(self, entity):
        self._entity = entity

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self._entity


class _FakeSession:
    def __init__(self, entities=None):
        self._entities = entities or {}
        self.commits = 0

    def query(self, model):
        return _FakeQuery(self._entities.get(model))

    def commit(self):
        self.commits += 1


class ParsePriorityTests(unittest.TestCase):
    def test_parse_platform_job_query_response_reads_priority(self):
        parsed = parse_platform_job_query_response(
            {
                "msg": "ok",
                "data": {
                    "status": "Running",
                    "priority": 90,
                    "priority_tier_id": 3,
                },
            }
        )

        self.assertEqual(parsed["status"], "Running")
        self.assertEqual(parsed["priority"], 90)
        self.assertEqual(parsed["priority_tier_id"], 3)

    def test_parse_priority_distinguishes_zero_from_missing(self):
        with self.subTest("zero"):
            parsed = parse_platform_job_query_response(
                {"data": {"status": "Running", "priority": 0}}
            )
            self.assertEqual(parsed["priority"], 0)

        with self.subTest("missing"):
            parsed = parse_platform_job_query_response(
                {"data": {"status": "Running"}}
            )
            self.assertIsNone(parsed["priority"])

        with self.subTest("invalid"):
            parsed = parse_platform_job_query_response(
                {"data": {"status": "Running", "priority": "not-a-number"}}
            )
            self.assertIsNone(parsed["priority"])


class PayloadAndSchemaPriorityTests(unittest.TestCase):
    def test_csghub_payload_only_sends_priority_tier_id(self):
        payload = build_csghub_payload(
            job_id="AC1",
            job_name="job",
            dag_tasks=[],
            priority_tier_id=9,
        )
        self.assertEqual(payload["priority_tier_id"], 9)
        self.assertNotIn("priority", payload)

        payload_without_priority = build_csghub_payload(
            job_id="AC2",
            job_name="job",
            dag_tasks=[],
        )
        self.assertNotIn("priority_tier_id", payload_without_priority)

    def test_request_and_response_schemas_keep_priority_fields(self):
        task = DataFormatTaskRequest(
            name="format",
            priority_tier_id=7,
            priority=80,
        )
        self.assertEqual(task.priority_tier_id, 7)
        self.assertEqual(task.priority, 80)

        datasource = DataSourceCreate(
            name="source",
            des="source",
            source_type=1,
            host="localhost",
            database="demo",
            priority_tier_id=7,
            priority=80,
        )
        self.assertEqual(datasource.priority_tier_id, 7)
        self.assertEqual(datasource.priority, 80)

        tool = Tool(name="tool", priority_tier_id=7, priority=80)
        self.assertEqual(tool.priority_tier_id, 7)
        self.assertEqual(tool.priority, 80)

        job = Job(
            job_id=1,
            job_name="job",
            status="Queued",
            priority_tier_id=7,
            priority=80,
        )
        shown = ShowJob.model_validate(job)
        self.assertEqual(shown.priority_tier_id, 7)
        self.assertEqual(shown.priority, 80)

    def test_priority_fields_are_excluded_from_operator_yaml(self):
        self.assertIn("priority_tier_id", exclude_fields_config)
        self.assertIn("priority", exclude_fields_config)

    def test_task_to_dict_exposes_priority(self):
        datasource = DataSource(
            name="source",
            des="source",
            source_type=1,
            host="localhost",
            database="demo",
            extra_config="{}",
        )
        collection_task = CollectionTask(
            task_uid="task-1",
            datasource_id=1,
            task_status=0,
            priority_tier_id=4,
            priority=0,
            created_at=datetime.now(),
        )
        collection_task.datasource = datasource
        collection_dict = collection_task.to_dict()
        self.assertEqual(collection_dict["priority_tier_id"], 4)
        self.assertEqual(collection_dict["priority"], 0)

        format_task = DataFormatTask(
            name="format",
            task_status=0,
            priority_tier_id=4,
            priority=0,
        )
        format_dict = format_task.to_dict()
        self.assertEqual(format_dict["priority_tier_id"], 4)
        self.assertEqual(format_dict["priority"], 0)


class SyncPriorityWritebackTests(unittest.TestCase):
    def _build_entities(self):
        job = Job(
            job_id=1,
            job_name="job",
            flow_id="AC1",
            status="Queued",
            priority_tier_id=5,
            priority=10,
            namespace_uuid="ns",
        )
        collection_task = CollectionTask(
            task_uid="task-1",
            datasource_id=1,
            flow_id="AA1",
            task_status=0,
            priority_tier_id=5,
            priority=10,
            namespace_uuid="ns",
        )
        format_task = DataFormatTask(
            name="format",
            flow_id="AB1",
            task_status=0,
            priority_tier_id=5,
            priority=10,
            namespace_uuid="ns",
        )
        return job, collection_task, format_task

    def test_sync_updates_priority_value_and_tier_id(self):
        for entity_type in ("job", "datasource", "formatify"):
            with self.subTest(entity_type):
                job, collection_task, format_task = self._build_entities()
                entities = {
                    Job: job,
                    CollectionTask: collection_task,
                    DataFormatTask: format_task,
                }
                session = _FakeSession(entities)
                flow_id = {
                    "job": "AC1",
                    "datasource": "AA1",
                    "formatify": "AB1",
                }[entity_type]
                entity = {
                    "job": job,
                    "datasource": collection_task,
                    "formatify": format_task,
                }[entity_type]

                sync_csghub_main_task_status(
                    session,
                    flow_id=flow_id,
                    csghub_job_id=None,
                    status="Running",
                    priority=88,
                    priority_tier_id=9,
                )
                self.assertEqual(entity.priority, 88)
                self.assertEqual(entity.priority_tier_id, 9)

                sync_csghub_main_task_status(
                    session,
                    flow_id=flow_id,
                    csghub_job_id=None,
                    status="Running",
                    priority=None,
                    priority_tier_id=None,
                )
                self.assertEqual(entity.priority, 88)
                self.assertEqual(entity.priority_tier_id, 9)

                sync_csghub_main_task_status(
                    session,
                    flow_id=flow_id,
                    csghub_job_id=None,
                    status="Running",
                    priority=0,
                    priority_tier_id=0,
                )
                self.assertEqual(entity.priority, 0)
                self.assertEqual(entity.priority_tier_id, 0)

    def test_status_query_writes_priority_value_and_tier_id(self):
        job = Job(
            job_id=1,
            job_name="job",
            flow_id="AC1",
            status="Queued",
            priority_tier_id=5,
            priority=10,
            namespace_uuid="ns",
            date_posted=datetime.now() - timedelta(hours=2),
        )
        session = _FakeSession({Job: job})
        platform_response = {
            "status": "Running",
            "priority": 77,
            "priority_tier_id": 99,
            "csghub_job_id": "remote-job-1",
            "raw_response": {
                "status": "Running",
                "priority": 77,
                "priority_tier_id": 99,
            },
            "subtask_items": [],
        }

        with mock.patch(
            "data_server.utils.csghub_status_sync.fetch_platform_job_status",
            return_value=platform_response,
        ), mock.patch(
            "data_server.utils.csghub_status_sync._ensure_bearer_authorization",
            return_value="Bearer token",
        ):
            sync_csghub_main_task_status_by_query(
                session,
                flow_id="AC1",
                csghub_job_id=None,
                user_token="Bearer token",
            )

        self.assertEqual(job.priority, 77)
        self.assertEqual(job.priority_tier_id, 99)

    def test_status_query_missing_priority_keeps_local_value(self):
        job = Job(
            job_id=1,
            job_name="job",
            flow_id="AC1",
            status="Queued",
            priority_tier_id=5,
            priority=10,
            namespace_uuid="ns",
            date_posted=datetime.now() - timedelta(hours=2),
        )
        session = _FakeSession({Job: job})
        platform_response = {
            "status": "Running",
            "priority": None,
            "priority_tier_id": None,
            "csghub_job_id": "remote-job-1",
            "raw_response": {"status": "Running"},
            "subtask_items": [],
        }

        with mock.patch(
            "data_server.utils.csghub_status_sync.fetch_platform_job_status",
            return_value=platform_response,
        ), mock.patch(
            "data_server.utils.csghub_status_sync._ensure_bearer_authorization",
            return_value="Bearer token",
        ):
            sync_csghub_main_task_status_by_query(
                session,
                flow_id="AC1",
                csghub_job_id=None,
                user_token="Bearer token",
            )

        self.assertEqual(job.priority, 10)
        self.assertEqual(job.priority_tier_id, 5)


if __name__ == "__main__":
    unittest.main()
