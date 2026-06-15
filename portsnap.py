#!/usr/bin/env python3
import platform
import subprocess
import re
import shutil
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple, Set


@dataclass
class PortEntry:
    port: int
    protocol: str
    pid: Optional[int]
    service: str
    state: str
    docker_service: str
    docker_port_mapping: str


def run_command(cmd: List[str]) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, check=False).stdout


def parse_docker_ports() -> Dict[Tuple[int, str], Tuple[Set[str], List[str]]]:
    mapping: Dict[Tuple[int, str], Tuple[Set[str], List[str]]] = {}

    if not shutil.which("docker"):
        return mapping

    output = run_command(["docker", "ps", "--format", "{{.Names}}\t{{.Ports}}"])
    for line in output.splitlines():
        if not line.strip():
            continue
        try:
            name, ports = line.split("\t", 1)
        except ValueError:
            continue

        for segment in [p.strip() for p in ports.split(",") if p.strip()]:
            port_match = re.search(r"(?:(?:0\.0\.0\.0|\[::\]|::|[\d\.]+):)?(\d+)->(\d+)/(tcp|udp)", segment)
            if not port_match:
                continue
            host_port = int(port_match.group(1))
            container_port = int(port_match.group(2))
            protocol = port_match.group(3).lower()

            key = (host_port, protocol)
            names, mappings = mapping.get(key, (set(), []))
            names.add(name)
            mappings.append(f"{host_port}->{container_port}/{protocol}")
            mapping[key] = (names, mappings)

    for key, (names, mappings) in list(mapping.items()):
        seen: Set[str] = set()
        unique_mappings = []
        for entry in mappings:
            if entry not in seen:
                seen.add(entry)
                unique_mappings.append(entry)
        mapping[key] = (names, unique_mappings)

    return mapping


def get_ports_macos() -> List[Tuple[int, str, Optional[int], str, str]]:
    output = run_command(["lsof", "-i", "-P", "-n"])
    rows: List[Tuple[int, str, Optional[int], str, str]] = []

    for line in output.splitlines()[1:]:
        parts = re.split(r"\s+", line)
        if len(parts) < 9:
            continue
        command = parts[0]
        pid = int(parts[1]) if parts[1].isdigit() else None
        protocol = parts[7].lower()
        name_field = parts[8]

        port_match = re.search(r":(\d+)", name_field)
        if not port_match:
            continue
        port = int(port_match.group(1))

        # lsof sometimes appends the socket state in parentheses at the line end
        state = ""
        if "(" in line and ")" in line:
            state_match = re.search(r"\(([^)]+)\)\s*$", line)
            if state_match:
                state = state_match.group(1)

        rows.append((port, protocol, pid, command, state))
    return rows


def get_ports_linux() -> List[Tuple[int, str, Optional[int], str, str]]:
    rows: List[Tuple[int, str, Optional[int], str, str]] = []

    if shutil.which("ss"):
        output = run_command(["ss", "-H", "-lntu", "-p"])

        for line in output.splitlines():
            line = line.strip()
            if not line:
                continue

            tokens = line.split()
            protocol = tokens[0].lower()
            if protocol not in ("tcp", "udp"):
                continue

            state = tokens[1] if len(tokens) > 1 else ""

            local_field = None
            for token in tokens:
                if re.search(r":\d+$", token) or re.search(r"\]:\d+$", token):
                    local_field = token
                    break
            if not local_field:
                continue

            port_match = re.search(r":(\d+)$", local_field)
            if not port_match:
                continue
            port = int(port_match.group(1))

            service = "-"
            pid = None
            process_match = re.search(r'users:\(\("([^"]+)",pid=(\d+)', line)
            if process_match:
                service = process_match.group(1)
                pid = int(process_match.group(2))

            rows.append((port, protocol, pid, service, state))
        return rows

    # fallback: lsof
    if shutil.which("lsof"):
        output = run_command(["lsof", "-i", "-P", "-n"])
        for line in output.splitlines()[1:]:
            parts = re.split(r"\s+", line)
            if len(parts) < 9:
                continue
            command = parts[0]
            pid = int(parts[1]) if parts[1].isdigit() else None
            protocol = parts[7].lower()
            name_field = parts[8]
            port_match = re.search(r":(\d+)", name_field)
            if not port_match:
                continue
            port = int(port_match.group(1))
            rows.append((port, protocol, pid, command, ""))
    return rows


def dedup_rows(rows: List[Tuple[int, str, Optional[int], str, str]]) -> List[Tuple[int, str, Optional[int], str, str]]:
    seen: Set[Tuple] = set()
    result = []
    for row in rows:
        key = (row[0], row[1], row[2], row[3], row[4])
        if key in seen:
            continue
        seen.add(key)
        result.append(row)
    return result


def build_entries(rows: List[Tuple[int, str, Optional[int], str, str]], docker_map: Dict) -> List[PortEntry]:
    entries: List[PortEntry] = []

    for port, protocol, pid, service, state in rows:
        names_and_mappings = docker_map.get((port, protocol))
        if names_and_mappings:
            names, mappings = names_and_mappings
            docker_service = ",".join(sorted(names))
            docker_port_mapping = "; ".join(mappings)
        else:
            docker_service = "-"
            docker_port_mapping = "-"

        entries.append(PortEntry(
            port=port, protocol=protocol, pid=pid, service=service,
            state=state, docker_service=docker_service, docker_port_mapping=docker_port_mapping
        ))

    host_keys = {(entry.port, entry.protocol) for entry in entries}
    for (port, protocol), (names, mappings) in docker_map.items():
        if (port, protocol) in host_keys:
            continue
        entries.append(PortEntry(
            port=port, protocol=protocol, pid=None, service="-",
            state="", docker_service=",".join(sorted(names)),
            docker_port_mapping="; ".join(mappings)
        ))

    entries.sort(key=lambda entry: (entry.port, entry.protocol))
    return entries


def print_table(entries: List[PortEntry]) -> None:
    print(f"{'PORT':<7}{'PROTOCOL':<10}{'PID':<8}{'SERVICE':<18}{'DOCKER_SERVICE':<26}{'STATE':<10}DOCKER_MAP")
    print("-" * 115)
    for entry in entries:
        pid_str = str(entry.pid) if entry.pid is not None else "-"
        state_str = f"({entry.state})" if entry.state else ""
        print(f"{entry.port:<7}{entry.protocol:<10}{pid_str:<8}{entry.service:<18}{entry.docker_service:<26}{state_str:<10}{entry.docker_port_mapping}")


def main():
    docker_map = parse_docker_ports()

    sysname = platform.system().lower()
    if sysname == "darwin":
        rows = get_ports_macos()
    else:
        rows = get_ports_linux()

    rows = dedup_rows(rows)
    entries = build_entries(rows, docker_map)
    print_table(entries)


if __name__ == "__main__":
    main()
