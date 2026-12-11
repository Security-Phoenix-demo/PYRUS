from providers import Phoenix, phoenix_team_sync


class Recorder:
    def __init__(self, monkeypatch):
        self.removed = []
        self.added = []
        self.logged_errors = []
        self.patch_calls = []
        monkeypatch.setattr(
            Phoenix, 'remove_tag_from_application',
            lambda tag_id, key, value, app_id, hdrs: self.removed.append((tag_id, key, value, app_id)))
        monkeypatch.setattr(
            Phoenix, 'add_tag_to_application',
            lambda key, value, app_id, hdrs: self.added.append((key, value, app_id)))
        monkeypatch.setattr(
            Phoenix, 'log_error',
            lambda *args, **kwargs: self.logged_errors.append((args, kwargs)))
        monkeypatch.setattr(
            Phoenix.requests, 'patch',
            lambda *args, **kwargs: self.patch_calls.append((args, kwargs)))


def run_env_update(monkeypatch, environment, tags, **kwargs):
    rec = Recorder(monkeypatch)
    existing = {'id': 'env-1', 'tags': tags}
    Phoenix.update_environment(environment, existing, {}, **kwargs)
    return rec


def test_env_sync_teams_false_makes_no_tag_calls(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': 'B'},
        [{'id': 't1', 'key': 'pteam', 'value': 'A'}], sync_teams=False)
    assert rec.removed == [] and rec.added == []


def test_desired_teams_rules():
    assert phoenix_team_sync.desired_pteams({'TeamName': 'A'}) == ['A']
    assert phoenix_team_sync.desired_pteams({'TeamName': '  '}) == []
    assert phoenix_team_sync.desired_pteams({'TeamName': None, 'Tags_label': ['pteam:X', 'env:prod']}) == ['X']
    assert phoenix_team_sync.desired_pteams({'TeamName': 'A', 'Tag_label': [{'key': 'pteam', 'value': 'A'}]}) == ['A']
    assert phoenix_team_sync.desired_pteams({'TeamName': 2024}) == ['2024']


def test_env_moved_to_new_team(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': 'B'},
        [{'id': 't1', 'key': 'pteam', 'value': 'A'}, {'id': 't2', 'key': 'status', 'value': 'live'}])
    assert rec.removed == [('t1', 'pteam', 'A', 'env-1')]
    assert rec.added == [('pteam', 'B', 'env-1')]


def test_env_unchanged_team_makes_no_calls(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': 'A'},
        [{'id': 't1', 'key': 'pteam', 'value': 'A'}])
    assert rec.removed == [] and rec.added == []


def test_env_without_team_strips_all_pteam(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': None},
        [{'id': 't1', 'key': 'pteam', 'value': 'A'},
         {'id': 't3', 'key': 'pteam', 'value': 'C'},
         {'id': 't2', 'key': 'status', 'value': 'live'}])
    assert sorted(r[0] for r in rec.removed) == ['t1', 't3']
    assert rec.added == []


def test_env_label_team_is_kept(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': 'A', 'Tags_label': ['pteam:X']},
        [{'id': 't1', 'key': 'pteam', 'value': 'A'}, {'id': 't4', 'key': 'pteam', 'value': 'X'}])
    assert rec.removed == [] and rec.added == []


def test_env_team_change_runs_without_other_payload(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': 'B'},
        [{'id': 't1', 'key': 'pteam', 'value': 'A'}])
    assert rec.removed and rec.added and rec.patch_calls == []


def test_pteam_tag_without_id_is_skipped(monkeypatch):
    rec = run_env_update(
        monkeypatch, {'Name': 'prod', 'TeamName': 'B'},
        [{'key': 'pteam', 'value': 'A'}])
    assert rec.removed == [] and len(rec.logged_errors) == 1
    assert rec.added == [('pteam', 'B', 'env-1')]


class ServiceRecorder:
    def __init__(self, monkeypatch):
        self.removed = []
        self.patch_calls = []
        monkeypatch.setattr(
            Phoenix, 'remove_tag_from_component',
            lambda tag_id, key, value, comp_id, hdrs: self.removed.append((tag_id, key, value, comp_id)))
        monkeypatch.setattr(Phoenix, 'log_error', lambda *args, **kwargs: None)

        class _Response:
            def raise_for_status(self):
                pass

        monkeypatch.setattr(
            Phoenix.requests, 'patch',
            lambda *args, **kwargs: self.patch_calls.append(kwargs.get('json')) or _Response())
        monkeypatch.setattr(Phoenix.time, 'sleep', lambda *_: None)

    @property
    def patched_tags(self):
        return [tag for call in self.patch_calls for tag in call.get('tags', [])]


def run_service_update(monkeypatch, service, existing_service, **kwargs):
    rec = ServiceRecorder(monkeypatch)
    Phoenix.update_service(service, 'svc-1', {}, existing_service=existing_service, **kwargs)
    return rec


def _svc_tags(*pteams):
    tags = [{'id': f's{i}', 'key': 'pteam', 'value': v} for i, v in enumerate(pteams, 1)]
    tags.append({'id': 'env-tag', 'key': 'env', 'value': 'prod'})
    return {'id': 'svc-1', 'name': 'api', 'tags': tags}


def test_service_moved_to_new_team(monkeypatch):
    rec = run_service_update(monkeypatch, {'Service': 'api', 'TeamName': 'B'}, _svc_tags('A'))
    assert rec.removed == [('s1', 'pteam', 'A', 'svc-1')]
    assert {'key': 'pteam', 'value': 'B'} in rec.patched_tags


def test_service_unchanged_team_makes_no_calls(monkeypatch):
    rec = run_service_update(monkeypatch, {'Service': 'api', 'TeamName': 'B'}, _svc_tags('B'))
    assert rec.removed == [] and rec.patch_calls == []


def test_service_label_team_is_kept(monkeypatch):
    rec = run_service_update(
        monkeypatch, {'Service': 'api', 'TeamName': 'A', 'Tag_label': 'pteam:X'}, _svc_tags('A', 'X'))
    assert rec.removed == []


def test_service_sync_teams_false_makes_no_tag_calls(monkeypatch):
    rec = run_service_update(
        monkeypatch, {'Service': 'api', 'TeamName': 'B'}, _svc_tags('A'), sync_teams=False)
    assert rec.removed == [] and rec.patch_calls == []


def test_service_without_team_strips_all_pteam(monkeypatch):
    rec = run_service_update(monkeypatch, {'Service': 'api', 'TeamName': None}, _svc_tags('A'))
    assert rec.removed == [('s1', 'pteam', 'A', 'svc-1')]
    assert rec.patch_calls == []


def test_service_without_tags_skips_removal(monkeypatch):
    rec = run_service_update(
        monkeypatch, {'Service': 'api', 'TeamName': 'B'}, {'id': 'svc-1', 'name': 'api'})
    assert rec.removed == []
    assert not any(t.get('key') == 'pteam' for t in rec.patched_tags)


def test_call_site_finds_service_by_id():
    cache = {'api-prod': {'id': 'svc-1', 'name': 'api-prod', 'tags': []}}
    assert phoenix_team_sync.find_service_by_id(cache, 'svc-1') is cache['api-prod']
    assert phoenix_team_sync.find_service_by_id(cache, 'nope') is None


def test_service_tag_update_connection_error_is_logged(monkeypatch):
    errors = []
    monkeypatch.setattr(Phoenix, 'remove_tag_from_component', lambda *args: None)
    monkeypatch.setattr(Phoenix, 'log_error', lambda *args, **kwargs: errors.append(args))
    monkeypatch.setattr(Phoenix.time, 'sleep', lambda *_: None)

    def refuse(*args, **kwargs):
        raise Phoenix.requests.exceptions.ConnectionError('connection refused')

    monkeypatch.setattr(Phoenix.requests, 'patch', refuse)
    Phoenix.update_service({'Service': 'api', 'TeamName': 'B'}, 'svc-1', {}, existing_service=_svc_tags('A'))
    assert [e[0] for e in errors] == ['Service Team Tags Update']
