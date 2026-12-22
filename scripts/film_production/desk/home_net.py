"""Which of this PC's addresses is the home network's, for phone review (phone.py): the one of the adapter that holds
the default gateway. Read from Windows itself (iphlpapi); nothing is sent and nothing is opened."""
from __future__ import annotations

import ctypes
import ipaddress
import logging
import socket
import struct

log = logging.getLogger("film-desk.phone")

HOME_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
ETHERNET, WIFI, UP = 6, 71, 1  # IfType and OperStatus, as Windows numbers them; a VPN's own kinds (PPP, tunnel) are others
VPN = ("vpn", "tap-", "tap adapter", "tunnel", "wintun", "wireguard", "tailscale", "zerotier", "hamachi", "anyconnect",
       "fortinet", "globalprotect", "pangp", "zscaler", "juniper", "pulse secure", "nordlynx", "mullvad", "cloudflare",
       "virtualbox", "vmware")
VIRTUAL = ("virtual", "vethernet")
SWITCH = "hyper-v"  # its outside switch takes over the network card's address and gateway, and is no hardware itself


def is_home(ip: str) -> bool:
    try:
        return any(ipaddress.ip_address(ip) in net for net in HOME_NETS)
    except ValueError:
        return False


def _windows_adapters() -> list[dict]:
    """GetAdaptersAddresses: every adapter that is up, with its IPv4 addresses, its gateways, and the hardware address of
    the first one."""
    P, U = ctypes.c_void_p, ctypes.c_ulong

    class Socket(ctypes.Structure):
        _fields_ = [("at", P), ("length", ctypes.c_int)]

    class Address(ctypes.Structure):
        pass
    Address._fields_ = [("length", U), ("flags", U), ("next", ctypes.POINTER(Address)), ("socket", Socket)]

    class Adapter(ctypes.Structure):
        pass
    Adapter._fields_ = [
        ("length", U), ("index", U), ("next", ctypes.POINTER(Adapter)), ("id", ctypes.c_char_p),
        ("unicast", ctypes.POINTER(Address)), ("anycast", P), ("multicast", P), ("dns", P), ("suffix", ctypes.c_wchar_p),
        ("about", ctypes.c_wchar_p), ("name", ctypes.c_wchar_p), ("mac", ctypes.c_ubyte * 8), ("mac_length", U),
        ("flags", U), ("mtu", U), ("kind", U), ("status", ctypes.c_int), ("index6", U), ("zones", U * 16), ("prefix", P),
        ("sends", ctypes.c_ulonglong), ("receives", ctypes.c_ulonglong), ("wins", P), ("gateway", ctypes.POINTER(Address))]

    def ipv4(node) -> list[str]:
        out = []
        while node:
            s = node.contents.socket
            if s.at and s.length >= 8:
                out.append(socket.inet_ntoa(ctypes.string_at(s.at + 4, 4)))  # sockaddr_in: family, port, address
            node = node.contents.next
        return out

    call = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    call.argtypes, call.restype = [U, U, P, P, P], U
    size = U(16384)
    for _ in range(5):  # the list can grow between two calls
        room = ctypes.create_string_buffer(size.value)
        code = call(socket.AF_INET, 0x2 | 0x4 | 0x8 | 0x80, None, room, ctypes.byref(size))  # no other lists; gateways
        if code != 111:  # ERROR_BUFFER_OVERFLOW
            break
    if code == 232:  # ERROR_NO_DATA: on no network
        return []
    if code:
        raise OSError(f"GetAdaptersAddresses answered {code}")
    out, node, known = [], ctypes.cast(room, ctypes.POINTER(Adapter)), _hardware()
    while node:
        a = node.contents
        if a.status == UP:
            gateways = [ip for ip in ipv4(a.gateway) if ip != "0.0.0.0"]
            out.append({"name": a.name or "", "about": a.about or "", "kind": a.kind, "addresses": ipv4(a.unicast),
                        "gateways": gateways, "hardware": known.get((a.index, gateways[0])) if gateways else None,
                        "physical": _physical(a.index, a.kind)})
        node = a.next
    return out


def _physical(index: int, kind: int) -> bool | None:
    """Whether Windows counts this adapter as hardware (GetIfEntry2's HardwareInterface); None when it does not say."""
    class Row(ctypes.Structure):
        _fields_ = [("luid", ctypes.c_ulonglong), ("index", ctypes.c_ulong), ("id", ctypes.c_ubyte * 16),
                    ("name", ctypes.c_ushort * 257), ("about", ctypes.c_ushort * 257), ("mac_length", ctypes.c_ulong),
                    ("mac", ctypes.c_ubyte * 32), ("own_mac", ctypes.c_ubyte * 32), ("mtu", ctypes.c_ulong),
                    ("kind", ctypes.c_ulong), ("tunnel", ctypes.c_int), ("medium", ctypes.c_int),
                    ("physical_medium", ctypes.c_int), ("access", ctypes.c_int), ("direction", ctypes.c_int),
                    ("flags", ctypes.c_ubyte), ("rest", ctypes.c_ubyte * 1024)]  # the rest is not read
    try:
        call = ctypes.WinDLL("iphlpapi").GetIfEntry2
    except AttributeError:
        return None
    call.argtypes, call.restype = [ctypes.c_void_p], ctypes.c_ulong
    row = Row(index=index)
    if call(ctypes.byref(row)) or (row.index, row.kind) != (index, kind):  # an answer about another adapter says nothing
        return None
    return bool(row.flags & 1)


def _is_offered(a: dict) -> bool:
    """A network card of this PC, or Hyper-V's switch over one, which holds the gateway in its place. What Windows does
    not count as hardware is out, so is a card whose driver is a VPN's; where Windows does not say, the names decide."""
    if a["kind"] not in (ETHERNET, WIFI):
        return False
    about, both = a["about"].lower(), f"{a['name']} {a['about']}".lower()
    if any(w in (about if a["physical"] else both) for w in VPN):
        return False
    if a["physical"] is None:
        return bool(a["gateways"]) or not any(w in both for w in (*VIRTUAL, SWITCH))
    return a["physical"] or (bool(a["gateways"]) and SWITCH in about)


def _hardware() -> dict[tuple[int, str], str]:
    """{(adapter, IPv4 address): hardware address} of the devices Windows has met, from its own table; nothing is sent."""
    call = ctypes.WinDLL("iphlpapi").GetIpNetTable
    call.argtypes, call.restype = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int], ctypes.c_ulong
    size = ctypes.c_ulong(16384)
    for _ in range(5):
        room = ctypes.create_string_buffer(size.value)
        code = call(room, ctypes.byref(size), 0)
        if code != 122:  # ERROR_INSUFFICIENT_BUFFER
            break
    out = {}
    for i in range(struct.unpack_from("<I", room)[0] if code == 0 else 0):  # else none are known
        index, length, mac, ip, kind = struct.unpack_from("<II8s4sI", room, 4 + 24 * i)
        if kind != 2 and 0 < length <= 8 and any(mac[:length]):  # 2: no longer valid
            out[index, socket.inet_ntoa(ip)] = mac[:length].hex("-")
    return out


def adapters() -> list[dict] | None:
    """None when they cannot be read."""
    try:
        return _windows_adapters()
    except (OSError, AttributeError, ValueError):
        log.exception("this PC's network adapters could not be read")
        return None


def home_addresses() -> list[dict]:
    """This PC's addresses on private networks: [{address, adapter: its name in Windows, offer: whether phone review
    may open it, home: it is surely the home network's, network: (the gateway's address, its hardware address), each None
    when there is none or it is not known; None itself when the adapters cannot be read}]. Only a network card's is
    offered (_is_offered), never a VPN's or a virtual machine's. With one card that holds a default gateway, only its
    address is; where that does not settle it, every other card's is, and none is home."""
    rows = adapters()
    if rows is None:  # not told apart at all
        try:
            found = socket.gethostbyname_ex(socket.gethostname())[2]
        except OSError:
            found = []
        return [{"address": ip, "adapter": None, "offer": True, "home": False, "network": None}
                for ip in dict.fromkeys(found) if is_home(ip)]
    out = []
    for a in rows:
        gate, real = bool(a["gateways"]), _is_offered(a)
        out += [{"address": ip, "adapter": a["name"], "offer": real, "home": real and gate,
                 "network": (a["gateways"][0] if gate else None, a["hardware"])}
                for ip in a["addresses"] if is_home(ip)]
    at_home = [x for x in out if x["home"]]
    for x in out:
        x["offer"] = x["home"] if at_home else x["offer"]
        x["home"] = x["home"] and len(at_home) == 1
    return out
