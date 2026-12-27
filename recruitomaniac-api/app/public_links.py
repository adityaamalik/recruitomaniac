"""Observe the HTTP response for a public CV link without loading its content."""

from ipaddress import ip_address, ip_network
from time import monotonic

import dns.exception
import dns.resolver
import httpx
import urllib3

GLOBAL_V6 = ip_network("2000::/3")
# Azure reserves this globally numbered address for host infrastructure.
PLATFORM_ADDRESS = ip_address("168.63.129.16")
MAX_REDIRECTS = 5
LINK_TIMEOUT = 12


class ExcludedDestination(ValueError):
    pass


def public_addresses(host: str, timeout: float) -> list[str]:
    # Use absolute DNS names to avoid the machine's private search domains.
    name = host.rstrip(".")
    try:
        addresses = [ip_address(name)]
    except ValueError:
        if "." not in name or name.endswith(
            (".localhost", ".local", ".internal", ".home.arpa")
        ):
            raise ExcludedDestination
        answers = dns.resolver.resolve_name(name + ".", lifetime=timeout, search=False)
        addresses = [ip_address(value) for value in answers.addresses()]
    if not addresses:
        raise dns.resolver.NoAnswer
    for address in addresses:
        if (
            not address.is_global
            or address.is_multicast
            or address.is_reserved
            or address == PLATFORM_ADDRESS
        ):
            raise ExcludedDestination
        if address.version == 6 and (
            address not in GLOBAL_V6 or address.sixtofour or address.teredo
        ):
            raise ExcludedDestination
    return [str(ip) for ip in sorted(addresses, key=lambda a: a.version)]


def request_headers(url: httpx.URL, address: str, timeout: float):
    host = url.raw_host.decode("ascii")
    # Connect to the vetted IP directly. Keep the original host for TLS verification
    # and virtual hosting, avoiding a second DNS lookup or proxy-provided routing.
    if url.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(
            address, 443, server_hostname=host, assert_hostname=host
        )
    else:
        pool = urllib3.HTTPConnectionPool(address, 80)
    host_header = f"[{host}]" if ":" in host else host
    with (
        pool,
        pool.urlopen(
            "GET",
            url.raw_path.decode("ascii"),
            headers={"Host": host_header, "User-Agent": "Recruitomaniac-LinkCheck/1.0"},
            timeout=urllib3.Timeout(total=timeout, connect=min(3, timeout)),
            redirect=False,
            retries=False,
            preload_content=False,
        ) as response,
    ):
        return response.status, response.headers.get("Location")


def check_link(raw: str) -> dict:
    deadline = monotonic() + LINK_TIMEOUT
    seen = set()
    try:
        url = httpx.URL(raw)
        for _ in range(MAX_REDIRECTS + 1):
            if (
                url.scheme not in ("http", "https")
                or not url.host
                or url.userinfo
                or "%" in url.host
                or url.port is not None
            ):
                raise ExcludedDestination
            key = str(url.copy_with(fragment=None))
            if key in seen:
                return {"status": "broken", "detail": "Redirect loop"}
            seen.add(key)
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            addresses = public_addresses(url.raw_host.decode("ascii"), remaining)
            for address in addresses:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError
                try:
                    code, location = request_headers(url, address, remaining)
                    break
                except urllib3.exceptions.NewConnectionError:
                    if address == addresses[-1]:
                        raise
            if code in (301, 302, 303, 307, 308) and location:
                url = url.join(location)
                continue
            if 200 <= code < 300:
                status = "working"
            elif code in (400, 404, 410, 414) or (300 <= code < 400 and not location):
                status = "broken"
            else:
                status = "unverified"
            return {"status": status, "detail": f"HTTP {code}"}
        return {"status": "unverified", "detail": "Check limit reached"}
    except ExcludedDestination:
        return {
            "status": "skipped",
            "detail": "Only public web destinations on standard ports are checked",
        }
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return {"status": "broken", "detail": "Domain has no address"}
    except (dns.exception.DNSException, urllib3.exceptions.HTTPError, OSError):
        return {"status": "unverified", "detail": "Could not confirm availability"}
    except (ValueError, httpx.InvalidURL, UnicodeError):
        return {"status": "unverified", "detail": "Invalid web address"}
