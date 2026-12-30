"""Chargé par Python au démarrage de chaque plugin du banc (sous le nom sitecustomize) : le plugin reste sur ce PC.

Ses pages n'écoutent que sur 127.0.0.1, et rien ne sort vers le réseau : pas de LED WLED allumées ni d'appareil piloté
pendant un essai. BANC_RESEAU=1 lève la seconde limite."""
import os, socket, socketserver

_bind = socketserver.TCPServer.server_bind


def server_bind(self):
    if self.server_address[0] in ("", "0.0.0.0"):
        self.server_address = ("127.0.0.1", self.server_address[1])
    _bind(self)


def ici(adresse):
    return not isinstance(adresse, tuple) or str(adresse[0]) in ("localhost", "::1", "") or str(adresse[0]).startswith("127.")


def garde(nom, rang):
    vrai = getattr(socket.socket, nom)

    def appel(self, *a):
        if not ici(a[rang]):
            raise OSError(101, "réseau coupé par le banc")
        return vrai(self, *a)
    setattr(socket.socket, nom, appel)


socketserver.TCPServer.server_bind = server_bind
if os.environ.get("BANC_RESEAU") != "1":
    for _nom, _rang in (("connect", 0), ("connect_ex", 0), ("sendto", -1)):
        garde(_nom, _rang)
