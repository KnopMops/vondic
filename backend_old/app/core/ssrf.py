"""
SSRF (Server-Side Request Forgery) protection utilities for Vondic.
Prevents internal network scanning, access to cloud metadata services,
Docker container IP exploitation, and local services.
"""
import ipaddress
import socket
from urllib.parse import urlparse
from typing import Tuple

# Blocked IP networks (IPv4 and IPv6)
BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),          # Current network
    ipaddress.ip_network("10.0.0.0/8"),         # Private-use (RFC 1918)
    ipaddress.ip_network("100.64.0.0/10"),      # Shared Address Space (Carrier-grade NAT)
    ipaddress.ip_network("127.0.0.0/8"),        # Loopback
    ipaddress.ip_network("169.254.0.0/16"),     # Link Local / Cloud Metadata (169.254.169.254)
    ipaddress.ip_network("172.16.0.0/12"),      # Private-use (RFC 1918, Docker bridges)
    ipaddress.ip_network("192.0.0.0/24"),       # IETF Protocol Assignments
    ipaddress.ip_network("192.0.2.0/24"),       # TEST-NET-1
    ipaddress.ip_network("192.88.99.0/24"),     # 6to4 Relay Anycast
    ipaddress.ip_network("192.168.0.0/16"),     # Private-use (RFC 1918)
    ipaddress.ip_network("198.18.0.0/15"),      # Network Interconnect Device Benchmark
    ipaddress.ip_network("198.51.100.0/24"),    # TEST-NET-2
    ipaddress.ip_network("203.0.113.0/24"),     # TEST-NET-3
    ipaddress.ip_network("224.0.0.0/4"),        # Multicast
    ipaddress.ip_network("240.0.0.0/4"),        # Reserved for Future Use
    ipaddress.ip_network("255.255.255.255/32"), # Broadcast
    # IPv6 blocked ranges
    ipaddress.ip_network("::1/128"),            # Loopback
    ipaddress.ip_network("::/128"),             # Unspecified
    ipaddress.ip_network("fc00::/7"),           # Unique Local Address (ULA)
    ipaddress.ip_network("fe80::/10"),          # Link-Local Unicast
    ipaddress.ip_network("ff00::/8"),           # Multicast
    ipaddress.ip_network("2001:db8::/32"),      # Documentation
]

BLOCKED_HOSTNAMES = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata.internal",
    "kubernetes.default",
    "kubernetes.default.svc",
    "redis",
    "rabbitmq",
    "postgres",
    "pgbouncer",
    "minio",
    "backend",
    "webrtc",
    "mailserver",
}


def is_ip_blocked(ip_addr: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Check if an IP address belongs to any blocked / private / internal CIDR range."""
    for network in BLOCKED_NETWORKS:
        if ip_addr in network:
            return True
    return False


def validate_url_ssrf(url: str) -> Tuple[bool, str]:
    """
    Validates a URL against SSRF vulnerabilities.
    Returns (is_safe, error_message).
    """
    if not url or not isinstance(url, str):
        return False, "URL is missing or invalid"

    trimmed = url.strip()
    try:
        parsed = urlparse(trimmed)
    except Exception:
        return False, "Malformed URL format"

    # Only allow http and https
    if parsed.scheme.lower() not in ("http", "https"):
        return False, f"Unsupported scheme '{parsed.scheme}'. Only http and https are permitted."

    hostname = parsed.hostname
    if not hostname:
        return False, "URL contains no valid host"

    host_lower = hostname.lower().strip(".")

    # Block well-known internal hostnames or local domains
    if host_lower in BLOCKED_HOSTNAMES:
        return False, f"Access to internal host '{hostname}' is blocked."

    if host_lower.endswith(".local") or host_lower.endswith(".internal"):
        return False, f"Access to internal domains is blocked."

    # Try parsing hostname directly as IP
    try:
        ip = ipaddress.ip_address(host_lower)
        if is_ip_blocked(ip):
            return False, f"Access to private/internal IP address '{ip}' is blocked."
        return True, ""
    except ValueError:
        pass  # Hostname is not a raw IP, proceed to DNS resolution

    # Resolve hostname via DNS
    try:
        addr_info = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as e:
        return False, f"Failed to resolve host '{hostname}': {e}"
    except Exception as e:
        return False, f"DNS resolution error for '{hostname}': {e}"

    if not addr_info:
        return False, f"No IP addresses resolved for '{hostname}'"

    for entry in addr_info:
        sockaddr = entry[4]
        ip_str = sockaddr[0]
        try:
            ip = ipaddress.ip_address(ip_str)
            if is_ip_blocked(ip):
                return False, f"Resolved IP '{ip}' for '{hostname}' is within a private or blocked range."
        except ValueError:
            return False, f"Invalid IP format '{ip_str}' resolved for '{hostname}'"

    return True, ""


def is_safe_url(url: str) -> bool:
    """Helper returning boolean True if URL is safe from SSRF."""
    safe, _ = validate_url_ssrf(url)
    return safe
