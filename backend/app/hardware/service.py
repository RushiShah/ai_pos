"""Attached devices are simulated: a job "succeeds" or fails as the device is set to behave.

A real driver replaces `_deliver`; jobs, status, errors and retry stay as they are.
"""
import textwrap
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.hardware.models import DeviceJob, RegisterDevice
from app.org.models import Register
from app.settings_ import registry
from app.settings_ import service as settings

Kind = Literal["printer", "kitchen_printer", "label_printer", "cash_drawer", "customer_display",
               "payment_terminal", "scale", "rfid"]
Behaviour = Literal["ok", "offline", "paper_out"]
FAULTS = {"offline": "Not connected", "paper_out": "Out of paper"}

registry.define("print.receipt_width", Annotated[int, Field(ge=24, le=48)], 42, ["tenant", "branch"])
registry.define("pos.drawer_no_sale", Literal["approver", "anyone", "never"], "approver", ["tenant", "branch"])


def fit(text: str, width: int) -> str:
    """Narrow paper: long rows are folded, never cut off."""
    return "\n".join(row for line in text.splitlines() for row in (textwrap.wrap(line, width) or [""]))


def _deliver(device: RegisterDevice, job: DeviceJob) -> None:
    error = FAULTS.get(device.simulate, "")
    job.attempts += 1
    job.status, job.error = ("failed", error) if error else ("done", "")
    device.status, device.last_error = ("error", error) if error else ("ready", "")


def send(db: Session, device: RegisterDevice, content: str) -> DeviceJob:
    job = DeviceJob(tenant_id=device.tenant_id, device_id=device.id, content=content, status="queued",
                    error="", attempts=0)
    db.add(job)
    _deliver(device, job)
    db.flush()
    return job


def retry(db: Session, job: DeviceJob) -> DeviceJob:
    _deliver(db.get(RegisterDevice, job.device_id), job)
    db.flush()
    return job


def devices(db: Session, register_id: UUID) -> list[RegisterDevice]:
    return list(db.scalars(select(RegisterDevice).where(
        RegisterDevice.register_id == register_id, RegisterDevice.archived_at.is_(None))
        .order_by(RegisterDevice.kind, RegisterDevice.name)))


def first(db: Session, register_id: UUID, kind: str) -> RegisterDevice | None:
    return next((d for d in devices(db, register_id) if d.kind == kind), None)


def kitchen_tickets(db: Session, branch_id: UUID, heading: str, items: list) -> None:
    """Print newly sent items on the printer of their station. A printer with no station takes the rest."""
    printers = list(db.scalars(
        select(RegisterDevice).join(Register, Register.id == RegisterDevice.register_id).where(
            Register.branch_id == branch_id, RegisterDevice.kind == "kitchen_printer",
            RegisterDevice.archived_at.is_(None))))
    stations = {p.station_id for p in printers}
    width = settings.get(db, "print.receipt_width", branch_id=branch_id)
    for printer in printers:
        rows = []
        for item in items:
            mine = item.station_id == printer.station_id if printer.station_id else item.station_id not in stations
            if mine and item.parent_item_id is None:
                rows.append(f"{item.quantity.normalize():f} x {item.name}")
                rows += [f"  + {m}" for m in item.modifiers]
                rows += [f"  ! {item.note}"] if item.note else []
        if rows:
            send(db, printer, fit("\n".join([heading, *rows]), width))
