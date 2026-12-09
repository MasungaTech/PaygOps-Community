from mock import patch
from pony.orm import commit, db_session, rollback

from shared.services.celery_queue_service import CeleryQueueService


class _Task:
    name = 'worker_app.tasks.generate_offline_tokens.refresh_offline_tokens_for_device'


class TestExecuteTaskAfterCommit:

    @db_session
    def test_task_is_sent_once_after_commit(self):
        calls = []

        def record(task, *args, **kwargs):
            calls.append((args, kwargs))

        with patch.object(CeleryQueueService, 'execute_task', side_effect=record):
            CeleryQueueService.execute_task_after_commit(_Task(), 42)
            CeleryQueueService.execute_task_after_commit(_Task(), 42)
            CeleryQueueService.execute_task_after_commit(_Task(), 43)
            assert calls == []
            commit()

        assert calls == [((42,), {}), ((43,), {})]

    @db_session
    def test_rollback_does_not_send_the_task(self):
        calls = []

        with patch.object(CeleryQueueService, 'execute_task', side_effect=lambda *args, **kwargs: calls.append(args)):
            CeleryQueueService.execute_task_after_commit(_Task(), 7)
            rollback()
            commit()

        assert calls == []
