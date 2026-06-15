# portsnap

A command-line tool that shows all listening ports on your machine. Including which process owns each port and whether it's mapped to a Docker container.

Works on **macOS** and **Linux**.

## Usage

```bash
python3 portsnap.py
```

No installation required. No third-party dependencies.

## Example output

```
PORT   PROTOCOL  PID     SERVICE           DOCKER_SERVICE            STATE     DOCKER_MAP
-------------------------------------------------------------------------------------------------------------------
53     udp       -       -                 pihole                    -         53->53/udp
80     tcp       -       -                 nginx_proxy               -         80->80/tcp
443    tcp       -       -                 nginx_proxy               -         443->443/tcp
5432   tcp       1847    postgres          -                         (LISTEN)  -
6379   tcp       2103    redis-server      -                         (LISTEN)  -
8000   tcp       -       -                 my_app                    -         6789->8000/tcp
8080   tcp       3412    python3           -                         (LISTEN)  -
```

## What it shows

| Column           | Description                                      |
|------------------|--------------------------------------------------|
| `PORT`           | Host port number                                 |
| `PROTOCOL`       | `tcp` or `udp`                                   |
| `PID`            | Process ID (if available)                        |
| `SERVICE`        | Process name owning the port                     |
| `DOCKER_SERVICE` | Docker container(s) mapped to this port          |
| `STATE`          | Socket state, e.g. `(LISTEN)`                    |
| `DOCKER_MAP`     | Full port mapping, e.g. `6789->8000/tcp`         |

## Requirements

- Python 3.7+
- `lsof` (macOS) or `ss` / `lsof` (Linux) — both are pre-installed on most systems
- Docker (optional) — if present, container port mappings are included automatically

## How it works

- On **macOS**: uses `lsof -i -P -n`
- On **Linux**: uses `ss -lntu -p` with `lsof` as fallback
- Docker port mappings are read from `docker ps` and correlated with host ports
- IPv4/IPv6 duplicate entries are deduplicated automatically
