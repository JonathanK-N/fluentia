"""Abonnement Premium : valable jusqu’à sa date de fin, sans pause ni paiement en ligne.

Chaque formule donne un nombre d’essais d’oral (une tâche 1, 2 ou 3 = un essai) pour toute sa période :
2 semaines → 15, 1 mois → 25, 2 mois → 40. Une séance échouée avant de commencer ne compte pas."""

import math

from django.utils import timezone

from .models import Subscription


def is_premium(user):
    sub = Subscription.objects.filter(user=user).first()
    return bool(sub) and sub.state() == "premium"


def speaking_balance(user):
    """Essais d’oral avec un Premium actif, ou None : ceux de la formule (période en cours) et ceux achetés en plus.

    Les essais de la formule passent en premier ; les essais achetés n’ont pas de date limite.
    Une séance échouée ne compte jamais."""
    sub = Subscription.objects.filter(user=user).first()
    if not sub or sub.state() != "premium":
        return None
    from pedagogy.models import SpeakingSession

    counted = SpeakingSession.objects.filter(user=user).exclude(status=SpeakingSession.Status.FAILED)
    plan_used = counted.filter(extra=False, started_at__gte=sub.period_started()).count()
    extra_used = counted.filter(extra=True)
    plan_total = sub.speaking_attempts()
    extra_left = max(0, sub.extra_speaking_attempts - extra_used.count())
    return {
        "plan_left": max(0, plan_total - plan_used), "plan_total": plan_total, "extra_left": extra_left,
        "extra_used_in_period": extra_used.filter(started_at__gte=sub.period_started()).count(),
    }


def speaking_allowance(user):
    """Essais d’oral avec un Premium actif : (restants, total de la période), ou None sans Premium actif."""
    balance = speaking_balance(user)
    if balance is None:
        return None
    left = balance["plan_left"] + balance["extra_left"]
    return left, balance["plan_total"] + balance["extra_left"] + balance["extra_used_in_period"]


def payload(user):
    sub = Subscription.objects.filter(user=user).first()
    now = timezone.now()
    state = sub.state(now) if sub else "free"
    remaining = (sub.premium_until - now).total_seconds() if state == "premium" else 0
    allowance = speaking_allowance(user) if state == "premium" else None
    balance = speaking_balance(user) if state == "premium" else None
    return {
        "status": state,
        "plan": sub.plan if sub else None,
        "plan_label": sub.get_plan_display() if sub else None,
        "premium_until": sub.premium_until if sub else None,
        "days_remaining": math.ceil(remaining / 86400),
        "speaking_attempts_left": allowance[0] if allowance else None,
        "speaking_attempts": allowance[1] if allowance else None,
        "extra_attempts_left": balance["extra_left"] if balance else 0,
        "free_trial_left": state != "premium" and free_trial_unused(user),
    }


def free_trial_unused(user):
    """Sans Premium : la tâche 1 offerte n’a pas encore été passée."""
    from pedagogy.models import SpeakingSession

    return not (SpeakingSession.objects.filter(user=user, subject__task_number=1)
                .exclude(status=SpeakingSession.Status.FAILED).exists())
