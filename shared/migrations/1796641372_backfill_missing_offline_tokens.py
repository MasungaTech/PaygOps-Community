from pony.orm import db_session

from shared.services.celery_queue_service import CeleryQueueService
from worker_app.tasks.generate_offline_tokens import backfill_missing_offline_tokens


@db_session
def up(db):
    CeleryQueueService.execute_task_after_commit(backfill_missing_offline_tokens)


@db_session
def down(db):
    pass
