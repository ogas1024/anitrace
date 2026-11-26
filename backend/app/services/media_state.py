"""Pure observation projection shared by detail and collection filtering."""
from datetime import datetime, timedelta, timezone
import hashlib
import json

from sqlalchemy import select

from app.api.schemas import Media, MediaBinding as BindingDTO
from app.db.models import MediaBinding, MediaObservation, ProviderState


def fingerprint(settings):
    return hashlib.sha256(json.dumps([settings.emby_base_url, settings.emby_token, sorted(settings.emby_library_ids)]).encode()).hexdigest()


def binding_view(row):
    return BindingDTO(**{key: getattr(row, key) for key in BindingDTO.model_fields})


def freshness(session):
    from app.db.models import AssociationJob
    days = session.get(AssociationJob, 'emby').interval_days
    return timedelta(days=days, hours=1)


def project(bindings, observations, provider, settings, max_age):
    if not bindings:
        return Media(state='unlinked', last_known_state=None, checked_at=None, stale=False)
    states, known, times = [], [], []
    stale = False
    for row in bindings:
        observation = observations.get(row.id)
        current = 'unknown'
        if observation:
            if observation.last_known_state:
                known.append(observation.last_known_state)
            if observation.checked_at:
                checked = datetime.fromisoformat(observation.checked_at.replace('Z', '+00:00'))
                times.append(checked)
                expired = datetime.now(timezone.utc) - checked > max_age
                stale = stale or expired
                if (not expired and settings and settings.emby_token and settings.emby_base_url and provider
                        and provider.identity == row.emby_server_id and provider.config_fingerprint == fingerprint(settings)
                        and observation.config_fingerprint == fingerprint(settings)
                        and provider.error_code not in {'IDENTITY_CHANGED', 'PROVIDER_AUTH_FAILED', 'SYNC_REQUIRED'}):
                    current = observation.state
        states.append(current)
    state = 'present' if 'present' in states else 'absent' if all(x == 'absent' for x in states) else 'unknown'
    last = 'present' if 'present' in known else 'absent' if len(known) == len(bindings) and all(x == 'absent' for x in known) else None
    # A fresh positive wins aggregation even when another target has expired.
    return Media(state=state, last_known_state=last, checked_at=max(times) if times else None,
                 stale=stale if state == 'unknown' else False)


def media_for_work(session, work_id):
    rows = list(session.scalars(select(MediaBinding).where(MediaBinding.work_id == work_id).order_by(MediaBinding.id)))
    observations = {x.binding_id: x for x in session.scalars(select(MediaObservation).join(MediaBinding).where(MediaBinding.work_id == work_id))}
    return rows, observations, project(rows, observations, session.get(ProviderState, 'emby'), session.info.get('emby_settings'), freshness(session))
