"""Lightweight system, GPU, network, and active-port telemetry monitor for DeskPulse."""

from __future__ import annotations

import shutil
import socket
import subprocess
import time
from collections import Counter, deque
from typing import Any

import psutil

from deskpulse.amd_gpu import AmdGpuMonitor


class SystemMonitor:
    """Samples CPU, RAM, GPU (AMD ADL2 / NVIDIA SMI), disk I/O, network rates, ports, and top processes."""

    def __init__(self, history_len: int = 40) -> None:
        self.hostname = socket.gethostname()
        self._last_time = time.monotonic()
        self._last_net = psutil.net_io_counters()
        self._last_disk = psutil.disk_io_counters()
        self._nvidia_smi = shutil.which("nvidia-smi")
        self._amd_gpu = AmdGpuMonitor() if not self._nvidia_smi else None
        self._ports_at = 0.0
        self._procs_at = 0.0
        self._cached_ports: list[int] = []
        self._cached_conns = 0
        self._cached_pid_conns: Counter[int] = Counter()
        self._cached_procs: list[dict[str, Any]] = []
        self.down_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        self.up_history: deque[float] = deque([0.0] * history_len, maxlen=history_len)
        # Prime psutil CPU percentages
        psutil.cpu_percent(interval=None, percpu=True)
        psutil.cpu_percent(interval=None)

    def _poll_gpu(self) -> dict[str, Any]:
        if self._amd_gpu and self._amd_gpu.available:
            return self._amd_gpu.read()
        if not self._nvidia_smi:
            return {"available": False}
        try:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            out = subprocess.check_output(
                [
                    self._nvidia_smi,
                    "--query-gpu=name,utilization.gpu,temperature.gpu,power.draw,memory.used,memory.total",
                    "--format=csv,noheader,nounits",
                ],
                timeout=1.5,
                stderr=subprocess.DEVNULL,
                creationflags=flags,
                text=True,
            ).strip()
            if out:
                parts = [p.strip() for p in out.splitlines()[0].split(",")]
                if len(parts) >= 6:
                    return {
                        "available": True,
                        "vendor": "nvidia",
                        "name": parts[0],
                        "util_percent": float(parts[1]),
                        "temp_c": float(parts[2]),
                        "power_w": float(parts[3]) if parts[3] not in ("N/A", "[N/A]", "") else None,
                        "mem_used_gb": round(float(parts[4]) / 1024.0, 2),
                        "mem_total_gb": round(float(parts[5]) / 1024.0, 2),
                    }
        except Exception:
            pass
        return {"available": False}

    def _poll_ports(self, now: float) -> tuple[list[int], int, Counter[int]]:
        if (now - self._ports_at) < 2.5:
            return self._cached_ports, self._cached_conns, self._cached_pid_conns
        self._ports_at = now
        ports: set[int] = set()
        established = 0
        pid_conns: Counter[int] = Counter()
        try:
            for c in psutil.net_connections(kind="inet"):
                if c.status == psutil.CONN_LISTEN and c.laddr:
                    ports.add(c.laddr.port)
                elif c.status == psutil.CONN_ESTABLISHED:
                    established += 1
                    if c.pid:
                        pid_conns[c.pid] += 1
        except (psutil.AccessDenied, OSError):
            pass
        self._cached_ports = sorted(ports)[:12]
        self._cached_conns = established
        self._cached_pid_conns = pid_conns
        return self._cached_ports, self._cached_conns, self._cached_pid_conns

    def _poll_processes(self, now: float, pid_conns: Counter[int]) -> list[dict[str, Any]]:
        if (now - self._procs_at) < 2.5:
            return self._cached_procs
        self._procs_at = now
        grouped: dict[str, dict[str, Any]] = {}
        for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
            try:
                info = p.info
                name = info.get("name") or ""
                if not name or name.lower() in ("system idle process", "idle"):
                    continue
                cpu = float(info.get("cpu_percent") or 0.0)
                mem_info = info.get("memory_info")
                mem_mb = (mem_info.rss / (1024 * 1024)) if mem_info else 0.0
                conns = int(pid_conns.get(info["pid"], 0))
                entry = grouped.get(name)
                if entry is None:
                    grouped[name] = {"name": name, "cpu": cpu, "mem_mb": mem_mb, "conns": conns}
                else:
                    entry["cpu"] += cpu
                    entry["mem_mb"] += mem_mb
                    entry["conns"] += conns
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue

        items = sorted(
            grouped.values(),
            key=lambda x: (x["conns"] > 0, x["cpu"], x["mem_mb"]),
            reverse=True,
        )
        # Keep top 5 meaningful rows normalized by logical cores so CPU% reads naturally
        cores = max(1, psutil.cpu_count(logical=True) or 1)
        self._cached_procs = [
            {
                "name": it["name"],
                "cpu": round(min(100.0, it["cpu"] / cores), 1),
                "mem_mb": round(it["mem_mb"], 0),
                "conns": it["conns"],
            }
            for it in items[:5]
        ]
        return self._cached_procs

    def sample(self) -> dict[str, Any]:
        now = time.monotonic()
        dt = max(now - self._last_time, 0.1)
        self._last_time = now

        per_core = psutil.cpu_percent(interval=None, percpu=True)
        cpu_total = round(sum(per_core) / len(per_core), 1) if per_core else 0.0
        freq = psutil.cpu_freq()
        freq_ghz = round(freq.current / 1000.0, 2) if freq else 0.0

        vm = psutil.virtual_memory()
        ram_pct = round(vm.percent, 1)
        ram_used_gb = round(vm.used / (1024**3), 1)
        ram_total_gb = round(vm.total / (1024**3), 0)

        net = psutil.net_io_counters()
        down_mbps = 0.0
        up_mbps = 0.0
        if net and self._last_net:
            down_mbps = max(0.0, (net.bytes_recv - self._last_net.bytes_recv) * 8 / dt / 1_000_000)
            up_mbps = max(0.0, (net.bytes_sent - self._last_net.bytes_sent) * 8 / dt / 1_000_000)
        self._last_net = net
        self.down_history.append(round(down_mbps, 2))
        self.up_history.append(round(up_mbps, 2))

        disk = psutil.disk_io_counters()
        read_mbps = 0.0
        write_mbps = 0.0
        if disk and self._last_disk:
            read_mbps = max(0.0, (disk.read_bytes - self._last_disk.read_bytes) / dt / (1024**2))
            write_mbps = max(0.0, (disk.write_bytes - self._last_disk.write_bytes) / dt / (1024**2))
        self._last_disk = disk

        ports, conns, pid_conns = self._poll_ports(now)
        procs = self._poll_processes(now, pid_conns)
        gpu = self._poll_gpu()

        return {
            "hostname": self.hostname,
            "cpu_total": cpu_total,
            "cpu_per_core": per_core,
            "cpu_ghz": freq_ghz,
            "ram_pct": ram_pct,
            "ram_used_gb": ram_used_gb,
            "ram_total_gb": ram_total_gb,
            "gpu": gpu,
            "down_mbps": round(down_mbps, 2),
            "up_mbps": round(up_mbps, 2),
            "down_history": list(self.down_history),
            "up_history": list(self.up_history),
            "disk_read_mbps": round(read_mbps, 1),
            "disk_write_mbps": round(write_mbps, 1),
            "ports": ports,
            "active_conns": conns,
            "procs": procs,
        }

    def close(self) -> None:
        if self._amd_gpu:
            self._amd_gpu.close()
