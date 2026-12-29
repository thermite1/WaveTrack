"""Find the current private IPv4 subnets on the Pi's network adapters."""
from functools import lru_cache
from ipaddress import IPv4Interface, IPv4Network
from pathlib import Path
from socket import AF_INET
from time import monotonic

import psutil

PRIVATE_NETWORKS = tuple(IPv4Network(value) for value in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


@lru_cache(maxsize=2)
def _active_networks(_refresh_window):
    adapters = psutil.net_if_stats()
    networks = set()
    for name, addresses in psutil.net_if_addrs().items():
        status = adapters.get(name)
        if status is None or not status.isup or not (Path("/sys/class/net") / name / "device").exists():
            continue
        for address in addresses:
            if address.family != AF_INET or not address.netmask:
                continue
            try:
                network = IPv4Interface(f"{address.address}/{address.netmask}").network
            except ValueError:
                continue
            if any(network.subnet_of(private) for private in PRIVATE_NETWORKS):
                networks.add(network)
    return tuple(networks)


def active_lan_networks():
    return _active_networks(int(monotonic() / 2))
