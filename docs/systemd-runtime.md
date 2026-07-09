# AgentDuck systemd runtime

AgentDuck runs from `/opt/news-collector` and is managed by systemd.

## Units

- `agentduck-backend.service`: backend API on port `8001`.
- `agentduck-pipelines.timer`: daily scheduler.
- `agentduck-pipelines.service`: one-shot collect/evaluate/write/deliver pipeline triggered by the timer.

The pipeline service must run inside the `news-collector` conda environment.
Production AI and mail credentials are provided by that environment, so running
the pipeline with the base Python interpreter will collect articles but fail
before writing and delivery.

Tracked unit files live in:

```text
deploy/systemd/agentduck-backend.service
deploy/systemd/agentduck-pipelines.service
deploy/systemd/agentduck-pipelines.timer
```

Installed unit files live in:

```text
/etc/systemd/system/agentduck-backend.service
/etc/systemd/system/agentduck-pipelines.service
/etc/systemd/system/agentduck-pipelines.timer
```

## Install or update units

Run as root on the server:

```bash
cd /opt/news-collector
install -m 0644 deploy/systemd/agentduck-backend.service /etc/systemd/system/agentduck-backend.service
install -m 0644 deploy/systemd/agentduck-pipelines.service /etc/systemd/system/agentduck-pipelines.service
install -m 0644 deploy/systemd/agentduck-pipelines.timer /etc/systemd/system/agentduck-pipelines.timer
systemd-analyze verify \
  /etc/systemd/system/agentduck-backend.service \
  /etc/systemd/system/agentduck-pipelines.service \
  /etc/systemd/system/agentduck-pipelines.timer
systemctl daemon-reload
systemctl enable --now agentduck-backend.service
systemctl enable --now agentduck-pipelines.timer
```

Do not enable an old `screen` session for AgentDuck after this migration.

## Backend operations

Status:

```bash
systemctl status agentduck-backend.service
```

Restart:

```bash
systemctl restart agentduck-backend.service
```

Logs:

```bash
journalctl -u agentduck-backend.service -f
```

The nginx `/api/` location proxies to:

```text
http://127.0.0.1:8001/
```

## Pipeline timer operations

Timer status:

```bash
systemctl status agentduck-pipelines.timer
systemctl list-timers --all | grep agentduck
```

Pipeline run status:

```bash
systemctl status agentduck-pipelines.service
journalctl -u agentduck-pipelines.service -n 100 --no-pager
```

Manual run:

```bash
systemctl start agentduck-pipelines.service
```

Manual runs trigger real collection, evaluation, writing, and delivery.

The timer runs daily at server-local `09:30`. The server timezone is `Asia/Shanghai`.

If any enabled pipeline fails, `agentduck-pipelines.service` exits non-zero.
This is intentional: `systemctl status agentduck-pipelines.service` and
`journalctl -u agentduck-pipelines.service` should show a failed run instead of
a false success.

## Current verification

After migration on 2026-07-08:

- `agentduck-backend.service` is `active/enabled`.
- `agentduck-pipelines.timer` is `active/enabled`.
- `agentduck-pipelines.service` is normally `inactive` until triggered.
- No `news-collector` screen sessions should remain.
- `https://agentduck.com/` returns `200`.
- `https://agentduck.com/api/me` returns `401` when unauthenticated, as expected.
