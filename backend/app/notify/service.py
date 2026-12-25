"""Telling staff what needs them, and sending customers their messages."""
import string
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.access import service as access
from app.core import breaker
from app.core.context import Ctx
from app.core.errors import AppError
from app.core.ids import new_id
from app.core.model import now
from app.customers.models import Customer
from app.notify.models import Message, Notification, Preference, Template
from app.providers import registry
from app.settings_ import registry as registry_
from app.settings_ import service as settings
from app.users.models import User

KINDS = {"order": "New online orders", "approval": "Approvals waiting", "stock": "Low stock",
         "expiry": "Batches expiring", "cash": "Till cash differences", "billing": "Plan and payment alerts"}
CHANNELS = ("email", "sms", "whatsapp", "push")
MAX_ATTEMPTS = 5

# key: (subject, body). The words in braces are all a message may use.
DEFAULTS = {
    "order.placed": ("Order {number}", "{business}: we have your order {number}, total {total}."),
    "order.ready": ("Order {number} is ready", "{business}: order {number} is ready."),
    "order.shipped": ("Order {number} is on its way", "{business}: order {number} has shipped. {tracking}"),
    "appointment.reminder": ("Your appointment", "{business}: {service} on {when}"),
    "membership.ending": ("Your membership", "Your {plan} membership ends on {date}. {action}"),
    "repair.estimate": ("Estimate for job {number}", "{business}, job {number}: the estimate is {total}. Reply to approve."),
    "repair.ready": ("Job {number} is ready", "{business}, job {number}: your {device} is ready to collect."),
}


TRANSLATIONS = {
    "es": {
        "order.placed": ("Pedido {number}", "{business}: hemos recibido su pedido {number}, total {total}."),
        "order.ready": ("Su pedido {number} está listo", "{business}: su pedido {number} está listo."),
        "order.shipped": ("Su pedido {number} va en camino", "{business}: su pedido {number} ha salido. {tracking}"),
        "appointment.reminder": ("Su cita", "{business}: {service} el {when}"),
        "membership.ending": ("Su abono", "Su abono {plan} termina el {date}. {action}"),
        "repair.estimate": ("Presupuesto del trabajo {number}",
                            "{business}, trabajo {number}: el presupuesto es {total}. Responda para aprobarlo."),
        "repair.ready": ("El trabajo {number} está listo",
                         "{business}, trabajo {number}: puede recoger su {device}."),
    },
    "fr": {
        "order.placed": ("Commande {number}", "{business} : nous avons reçu la commande {number}, total {total}."),
        "order.ready": ("La commande {number} est prête", "{business} : la commande {number} est prête."),
        "order.shipped": ("La commande {number} est en route",
                          "{business} : la commande {number} a été expédiée. {tracking}"),
        "appointment.reminder": ("Votre rendez-vous", "{business} : {service} le {when}"),
        "membership.ending": ("Votre abonnement", "Votre abonnement {plan} se termine le {date}. {action}"),
        "repair.estimate": ("Devis du travail {number}",
                            "{business}, travail {number} : le devis est de {total}. Répondez pour accepter."),
        "repair.ready": ("Le travail {number} est prêt",
                         "{business}, travail {number} : vous pouvez récupérer votre {device}."),
    },
    "hi": {
        "order.placed": ("ऑर्डर {number}", "{business}: आपका ऑर्डर {number} मिल गया है, कुल {total}।"),
        "order.ready": ("ऑर्डर {number} तैयार है", "{business}: ऑर्डर {number} तैयार है।"),
        "order.shipped": ("ऑर्डर {number} रास्ते में है", "{business}: ऑर्डर {number} भेज दिया गया है। {tracking}"),
        "appointment.reminder": ("आपका अपॉइंटमेंट", "{business}: {service}, {when}"),
        "membership.ending": ("आपकी सदस्यता", "आपकी {plan} सदस्यता {date} को समाप्त होगी। {action}"),
        "repair.estimate": ("काम {number} का अनुमान",
                            "{business}, काम {number}: अनुमान {total} है। मंज़ूरी के लिए जवाब दें।"),
        "repair.ready": ("काम {number} तैयार है", "{business}, काम {number}: आपका {device} ले जाने के लिए तैयार है।"),
    },
    "ar": {
        "order.placed": ("الطلب {number}", "{business}: استلمنا طلبك {number}، الإجمالي {total}."),
        "order.ready": ("طلبك {number} جاهز", "{business}: الطلب {number} جاهز."),
        "order.shipped": ("طلبك {number} في الطريق", "{business}: تم شحن الطلب {number}. {tracking}"),
        "appointment.reminder": ("موعدك", "{business}: {service} في {when}"),
        "membership.ending": ("اشتراكك", "ينتهي اشتراكك {plan} في {date}. {action}"),
        "repair.estimate": ("تقدير المهمة {number}",
                            "{business}، المهمة {number}: التقدير {total}. يرجى الرد للموافقة."),
        "repair.ready": ("المهمة {number} جاهزة", "{business}، المهمة {number}: {device} جاهز للاستلام."),
    },
}
LANGUAGES = ("en", *TRANSLATIONS)

registry_.define("messages.language", Literal["en", "es", "fr", "hi", "ar"], "en", ["tenant"])


def default_words(key: str, language: str) -> tuple[str, str]:
    return TRANSLATIONS.get(language, {}).get(key, DEFAULTS[key])


def fields(key: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(" ".join(DEFAULTS[key])) if name}


def check_template(key: str, subject: str, body: str) -> None:
    allowed = fields(key)
    try:
        used = {name for _, name, _, _ in string.Formatter().parse(f"{subject} {body}") if name is not None}
    except ValueError:
        raise AppError(422, "validation_error", "Braces do not match") from None
    if used - allowed:
        raise AppError(422, "validation_error", "Use only " + ", ".join(sorted("{%s}" % a for a in allowed)))


def _words(db: Session, key: str, values: dict, language: str) -> tuple[str, str]:
    own = db.scalar(select(Template).where(Template.key == key, Template.language == language))
    subject, body = (own.subject, own.body) if own else default_words(key, language)
    safe = {name: str(values.get(name, "")) for name in fields(key)}
    # fields are plain names (checked when saved), so formatting cannot reach into objects
    return subject.format(**safe).strip(), body.format(**safe).strip()


def attempt(message: Message) -> None:
    provider = f"provider:{message.channel}"
    if not breaker.allow(provider):
        message.status, message.error = "failed", "Waiting for the provider to recover"
        return
    message.attempts += 1
    try:
        if message.channel == "email":
            registry.email().send(message.recipient, message.subject, message.body)
        elif message.channel == "push":
            registry.push().send(message.recipient, message.body)
        else:  # WhatsApp goes through the simulated message provider too
            registry.sms().send(message.recipient, message.body)
        message.status, message.error = "sent", ""
        breaker.record(provider, True)
    except Exception as error:  # a provider being down must not undo the work that caused the message
        message.status, message.error = "failed", str(error)[:500]
        breaker.record(provider, False)


def send(db: Session, tenant_id: UUID, channel: str, to: str, subject: str, body: str) -> None:
    message = Message(tenant_id=tenant_id, channel=channel, recipient=to, subject=subject, body=body,
                      status="queued", attempts=0, error="")
    db.add(message)
    attempt(message)
    db.flush()


def customer(db: Session, tenant_id: UUID, key: str, *, phone: str | None = None, email: str | None = None,
             **values) -> None:
    """A message about something the customer asked for. Marketing goes through campaigns and consent."""
    theirs = db.scalar(select(Customer.language).where(
        Customer.language != "", Customer.phone == phone if phone else Customer.email == email).limit(1))
    subject, body = _words(db, key, values, theirs or settings.get(db, "messages.language"))
    if phone:
        send(db, tenant_id, "sms", phone, subject, body)
    elif email:
        send(db, tenant_id, "email", email, subject, body)


def retry(db: Session) -> int:
    rows = db.scalars(select(Message).where(Message.status == "failed", Message.attempts < MAX_ATTEMPTS)
                      .with_for_update(skip_locked=True).limit(200)).all()
    for message in rows:
        attempt(message)
    return sum(m.status == "sent" for m in rows)


def staff(db: Session, tenant_id: UUID, permission: str, kind: str, title: str, body: str, *, link: str = "/",
          branch_id: UUID | None = None, dedupe: str | None = None, but: UUID | None = None) -> None:
    """Tell everyone who holds the permission there, the way each of them chose."""
    scope = access.Scope("branch", branch_id) if branch_id else None
    choices = {p.user_id: p.choices for p in db.scalars(select(Preference))}
    for user in db.scalars(select(User).where(User.status == "active")):
        ctx = Ctx(tenant_id, user.id, None, None)
        allowed = access.can(db, ctx, permission, scope) if scope else access.allowed_ids(db, ctx, permission, "branch") != set()
        if user.id == but or not allowed:
            continue
        chosen = choices.get(user.id, {}).get(kind, {"app": True, "email": False})
        if chosen.get("app"):
            db.execute(insert(Notification).values(
                id=new_id(), created_at=now(), tenant_id=tenant_id, user_id=user.id, kind=kind, title=title,
                body=body, link=link, dedupe=dedupe).on_conflict_do_nothing())
        if chosen.get("email"):
            send(db, tenant_id, "email", user.email, title, body)
        if chosen.get("push"):
            send(db, tenant_id, "push", user.email, title, body)
