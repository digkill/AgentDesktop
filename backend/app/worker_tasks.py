import subprocess
from datetime import datetime

from sqlalchemy.orm import Session

from .celery_app import celery_app
from .config import settings
from .database import SessionLocal
from .models import Run, Task


@celery_app.task(bind=True, name="run_interpreter_task")
def run_interpreter_task(self, run_id: int) -> None:
    db: Session = SessionLocal()
    try:
        run = db.query(Run).filter(Run.id == run_id).first()
        if not run:
            return
        task = db.query(Task).filter(Task.id == run.task_id).first()
        if not task:
            run.status = "failed"
            run.report = "Task not found"
            run.finished_at = datetime.utcnow()
            db.add(run)
            db.commit()
            return

        run.status = "running"
        run.started_at = datetime.utcnow()
        task.status = "running"
        db.add(task)
        db.add(run)
        db.commit()

        cmd = [
            settings.interpreter_bin,
            "-y",
            "-os",
            "--vision",
            "--model",
            settings.interpreter_model,
        ]
        if settings.interpreter_api_key:
            cmd.extend(["--api_key", settings.interpreter_api_key])

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )

        if proc.stdin:
            proc.stdin.write(task.prompt + "\n")
            proc.stdin.write("exit\n")
            proc.stdin.flush()
            proc.stdin.close()

        if proc.stdout:
            for line in proc.stdout:
                run = db.query(Run).filter(Run.id == run_id).first()
                if not run:
                    proc.terminate()
                    return
                if run.cancel_requested:
                    proc.terminate()
                    run.status = "stopped"
                    run.finished_at = datetime.utcnow()
                    run.report = _build_report(run.output, run.status)
                    task.status = "stopped"
                    db.add(task)
                    db.add(run)
                    db.commit()
                    return
                run.output = (run.output or "") + line
                db.add(run)
                db.commit()

        return_code = proc.wait(timeout=30)
        run = db.query(Run).filter(Run.id == run_id).first()
        if not run:
            return
        task = db.query(Task).filter(Task.id == run.task_id).first()
        run.status = "completed" if return_code == 0 else "failed"
        run.finished_at = datetime.utcnow()
        run.report = _build_report(run.output, run.status)
        if task:
            task.status = run.status
            db.add(task)
        db.add(run)
        db.commit()
    except Exception as exc:  # noqa: BLE001
        run = db.query(Run).filter(Run.id == run_id).first()
        if run:
            run.status = "failed"
            run.finished_at = datetime.utcnow()
            run.output = (run.output or "") + f"\n[internal-error] {exc}\n"
            run.report = _build_report(run.output, run.status)
            db.add(run)
            db.commit()
    finally:
        db.close()


def _build_report(output: str, status: str) -> str:
    tail = "\n".join((output or "").strip().splitlines()[-40:])
    return f"Run status: {status}\n\nLast output:\n{tail}"
