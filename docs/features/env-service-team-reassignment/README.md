# Environment and service team reassignment

## What

When an existing environment or service is synced, PYRUS makes its team
(`pteam`) tags match the YAML: it adds the desired team and removes any other
team. Applications and components already worked this way.

## Why

Before, changing `TeamName` on an environment or service added the new team
but left the old one, so the entity stayed in both teams until someone removed
the old tag by hand.

## How to use

Change `TeamName` on the environment (services inherit it unless they set
their own) and run the cloud action:

```yaml
Environment Groups:
  - Name: Production
    Type: CLOUD
    Status: Production
    Responsable: owner@example.com
    Tier: 1
    TeamName: Platform-B          # was Platform-A
    Services:
      - Service: web-cluster
        Type: Cloud
        # TeamName inherited from the environment; set it here to override
```

```bash
cd "Python script"
python run-phx.py --config-ini Resources/config.ini --action_cloud true
```

Field reference: [`docs/reference/yaml-schema.md`](../../reference/yaml-schema.md).

## Inputs / Outputs

- Input: `TeamName` on an environment or service. For services, `pteam`
  values in `Tag_label` / `Tags_label` also count as desired teams.
  Environment `Tag_label` / `Tags_label` are not loaded, so environment teams
  come only from `TeamName`.
- Output, environment: stale `pteam` tags removed and missing ones added
  through `/v1/applications/{id}/tags`.
- Output, service: stale `pteam` tags removed through
  `/v1/components/{id}/tags`; missing ones added in the existing tag
  `PATCH /v1/components/{id}`.
- Errors go to `errors.log` as `Environment Team Tags Update` or
  `Service Team Tags Update`. The run continues.

## Where it lives

**PYRUS core**:

- `Python script/providers/phoenix_team_sync.py` — desired-team rules and the
  remove/add logic
- `Python script/providers/Phoenix.py` — calls from `update_environment`,
  `update_service` and `add_environment_services`
- `Python script/providers/autogroup_orchestrator.py` — passes
  `sync_teams=False`
- `Python script/tests/test_team_reassignment.py` — tests

## Dependencies

- Teams sync: the team named in `TeamName` should exist in Phoenix.
- No new libraries.

## Gotchas

- A team added to an environment or service only in the Phoenix UI is removed
  on the next sync unless the YAML names it.
- An environment or service with no `TeamName` loses all its `pteam` tags.
- `--action_autogroup` never adds or removes teams. Generated environments
  carry no `TeamName`, so syncing there would strip every team.
- A newly created service is skipped on its first run (it was just created
  with its team).
- A `pteam` tag returned without an id is logged and left in place.
- There is no record of previous teams. To undo a wrong removal, fix
  `TeamName` and re-run, or re-add the team in the Phoenix UI.
