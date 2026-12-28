"""Observe the HTTP response for a public CV link and optionally read a bounded document."""

import asyncio
from ipaddress import ip_address, ip_network

import dns.asyncresolver
import dns.exception
import dns.resolver
import httpx

GLOBAL_V6 = ip_network("2000::/3")
# Azure reserves this globally numbered address for host infrastructure.
PLATFORM_ADDRESS = ip_address("168.63.129.16")
MAX_REDIRECTS = 5
LINK_TIMEOUT = 12


class ExcludedDestination(ValueError):
    pass


def is_web_url(url: httpx.URL) -> bool:
    return url.scheme in ("http", "https") and bool(url.host) and not url.userinfo


async def public_addresses(host: str) -> list[str]:
    # Use absolute DNS names to avoid the machine's private search domains.
    name = host.rstrip(".")
    try:
        addresses = [ip_address(name)]
    except ValueError:
        if "." not in name or name.endswith(
            (".localhost", ".local", ".internal", ".home.arpa")
        ):
            raise ExcludedDestination
        answers = await dns.asyncresolver.resolve_name(
            name + ".", lifetime=LINK_TIMEOUT, search=False
        )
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


async def fetch_status(
    url: httpx.URL, address: str, *, document: dict | None = None
) -> tuple[int, str | None]:
    host = url.raw_host.decode("ascii")
    # Pin the TCP connection to the vetted IP, preserving the original TLS and HTTP host.
    # A fresh client per hop also keeps cookies and connections out of subsequent hops.
    async with (
        httpx.AsyncClient(
            trust_env=False, timeout=httpx.Timeout(LINK_TIMEOUT, connect=3)
        ) as client,
        client.stream(
            "GET",
            url.copy_with(host=address),
            headers={
                "Host": f"[{host}]" if ":" in host else host,
                "Accept-Encoding": "identity",
                "User-Agent": "Recruitomaniac-LinkCheck/1.0",
            },
            extensions={"sni_hostname": host},
        ) as response,
    ):
        if document is not None and response.status_code == 200:
            mime = (
                response.headers.get("content-type", "").split(";")[0].strip().lower()
            )
            if (
                mime in ("text/html", "text/plain")
                and response.headers.get("content-encoding", "identity") == "identity"
            ):
                # Never decompress untrusted input or buffer an unlimited response.
                body = bytearray()
                async for part in response.aiter_raw(16384):
                    body.extend(part)
                    if len(body) >= 768_000:
                        break
                document.update(
                    url=str(url),
                    html=mime == "text/html",
                    body=body.decode("utf-8", "replace"),
                )
        return response.status_code, response.headers.get("Location")


async def observe(raw: str, **options) -> dict:
    url = httpx.URL(raw)
    seen = set()
    for _ in range(MAX_REDIRECTS + 1):
        # IPv6 zone IDs select a local interface and are outside the public-link policy.
        if not is_web_url(url) or "%" in url.host or url.port is not None:
            raise ExcludedDestination
        key = str(url.copy_with(fragment=None))
        if key in seen:
            return {"status": "unverified", "detail": "Redirect loop"}
        seen.add(key)
        addresses = await public_addresses(url.raw_host.decode("ascii"))
        for index, address in enumerate(addresses):
            try:
                code, location = await fetch_status(url, address, **options)
                break
            except (httpx.ConnectTimeout, httpx.ConnectError):
                if index + 1 == len(addresses):
                    raise
        if code in (301, 302, 303, 307, 308) and location:
            url = url.join(location)
            continue
        if 200 <= code < 300:
            status = "working"
        elif code in (404, 410):
            status = "broken"
        else:
            status = "unverified"
        return {"status": status, "detail": f"HTTP {code}"}
    return {"status": "unverified", "detail": "Redirect limit reached"}


async def bounded_check(raw: str, **options) -> dict:
    try:
        # One cancellation deadline covers DNS, every address, redirects and partial headers.
        async with asyncio.timeout(LINK_TIMEOUT):
            return await observe(raw, **options)
    except TimeoutError:
        return {"status": "unverified", "detail": "Check timed out"}
    except ExcludedDestination:
        return {
            "status": "skipped",
            "detail": "Only public web destinations on standard ports are checked",
        }
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return {"status": "broken", "detail": "Domain has no address"}
    except (dns.exception.DNSException, httpx.HTTPError, OSError):
        return {"status": "unverified", "detail": "Could not confirm availability"}
    except (ValueError, httpx.InvalidURL, UnicodeError):
        return {"status": "unverified", "detail": "Invalid web address"}


def check_link(raw: str) -> dict:
    return asyncio.run(bounded_check(raw))
