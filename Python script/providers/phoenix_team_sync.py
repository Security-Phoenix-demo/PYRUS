"""
Team (pteam tag) reassignment for environments and services.

Split out of Phoenix.py because Phoenix.py is grandfathered (rule 02) and must
not gain new top-level functions. Phoenix.update_environment and
Phoenix.update_service call into this module.

Applications and components already move between teams on update: stale pteam
tags are removed and the desired team is added. These helpers give
environments and services the same behaviour. The desired teams are the
resolved TeamName plus any pteam values in Tag_label / Tags_label; every other
pteam tag on the entity is removed.
"""
from __future__ import annotations


def desired_pteams(item: dict) -> list[str]:
    """Desired pteam values for an environment/service: resolved TeamName first, then
    pteam values declared in Tag_label / Tags_label. De-duplicated, order preserved."""
    from providers import Phoenix  # deferred: Phoenix imports this module at load time

    teams = []

    def _add(value):
        if isinstance(value, int) and not isinstance(value, bool):
            value = str(value)
        if isinstance(value, str) and value.strip() and value.strip() not in teams:
            teams.append(value.strip())

    _add(item.get('TeamName'))

    entries = []
    tag_label = item.get('Tag_label')
    if isinstance(tag_label, (str, dict)):
        entries.append(tag_label)
    elif isinstance(tag_label, list):
        entries.extend(tag_label)
    tags_label = item.get('Tags_label')
    if isinstance(tags_label, list):
        entries.extend(tags_label)

    for entry in entries:
        if isinstance(entry, str):
            parsed = Phoenix.process_tag_string(entry)
        elif isinstance(entry, dict):
            parsed = entry
        else:
            continue
        if parsed.get('key') == 'pteam':
            _add(parsed.get('value'))
    return teams


def find_service_by_id(services_cache: dict, service_id: str) -> dict | None:
    """Return the first cached service whose 'id' equals service_id, else None."""
    return next((s for s in services_cache.values() if s.get('id') == service_id), None)


def _stale_pteam_tags(tags: list, desired: list, operation: str, name: str) -> list:
    """pteam tags not in desired. Tags without an id are logged and skipped."""
    from providers import Phoenix

    stale = []
    for tag in tags:
        if tag.get('key') != 'pteam' or tag.get('value') in desired:
            continue
        if not tag.get('id'):
            Phoenix.log_error(operation, name, 'N/A', f"pteam tag without id: {tag.get('value')}")
            continue
        stale.append(tag)
    return stale


def sync_environment_teams(environment: dict, existing_environment: dict, headers2: dict) -> bool:
    """Make the environment's pteam tags match its desired teams. Returns True on error."""
    from providers import Phoenix

    operation = 'Environment Team Tags Update'
    try:
        desired = desired_pteams(environment)
        env_tags = existing_environment.get('tags') or []
        for tag in _stale_pteam_tags(env_tags, desired, operation, environment['Name']):
            Phoenix.remove_tag_from_application(tag['id'], 'pteam', tag['value'], existing_environment['id'], headers2)
        existing_teams = {t.get('value') for t in env_tags if t.get('key') == 'pteam'}
        for team in desired:
            if team not in existing_teams:
                Phoenix.add_tag_to_application('pteam', team, existing_environment['id'], headers2)
    except Exception as e:
        Phoenix.log_error(operation, environment['Name'], 'N/A', str(e))
        print(f"└─ Warning: Failed to update environment team tags: {str(e)}")
        return True
    return False


def remove_stale_service_teams(service: dict, existing_service_id: str, headers2: dict,
                               existing_service: dict | None, sync_teams: bool) -> list[str]:
    """Remove the service's stale pteam tags and return its desired teams.

    Returns [] (and touches nothing) when opted out, or when the service was just
    created with its team (the cached entry has no 'tags' key)."""
    from providers import Phoenix

    if not (sync_teams and existing_service is not None and 'tags' in existing_service):
        return []
    operation = 'Service Team Tags Update'
    desired = desired_pteams(service)
    try:
        stale = _stale_pteam_tags(existing_service.get('tags') or [], desired, operation, service['Service'])
        for tag in stale:
            Phoenix.remove_tag_from_component(tag['id'], 'pteam', tag['value'], existing_service_id, headers2)
    except Exception as e:
        Phoenix.log_error(operation, service['Service'], 'N/A', str(e))
        print(f" ! Warning: Failed to update service team tags: {e}")
    return desired


def missing_service_teams(desired: list, existing_service: dict | None, tags_to_add: list) -> list[dict]:
    """pteam tags to add: desired teams the service lacks and tags_to_add doesn't already carry."""
    existing_tags = (existing_service or {}).get('tags') or []
    have = {t.get('value') for t in existing_tags if t.get('key') == 'pteam'}
    have |= {t.get('value') for t in tags_to_add if t.get('key') == 'pteam'}
    return [{'key': 'pteam', 'value': team} for team in desired if team not in have]
