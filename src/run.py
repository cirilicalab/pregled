"""Run the Pregled automation for every known store.

Run:  .venv/bin/python src/run.py
Exits 0 only if every store produced a reliable score card.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "automation"))

import pregled
from aksa import Aksa
from alexandar import Alexandar
from aliexpress import Aliexpress
from ananas import Ananas
from apotekasrbotrade import ApotekaSrbotrade
from avangardia import Avangardia
from bazzar import Bazzar
from benu import Benu
from bigbang import Bigbang
from bomar import Bomar
from buzzsneakers import Buzzsneakers
from coolshop import Coolshop
from decathlon import Decathlon
from delfi import Delfi
from dexy import Dexy
from dm import Dm
from drmax import DrMax
from ekupi import Ekupi
from eplaneta import Eplaneta
from etsport import EtSport
from formaideale import Formaideale
from gamecentar import Gamecentar
from gigatron import Gigatron
from inshop import Inshop
from jasmin import Jasmin
from jysk import Jysk
from kliklak import Kliklak
from laguna import Laguna
from lcwaikiki import LcWaikiki
from legend import Legend
from limundo import Limundo
from kupindo import Kupindo
from lilly import Lilly
from malasrpskaprodavnica import MalaSrpskaProdavnica
from matis import Matis
from maxi import Maxi
from obucametro import Obucametro
from officeshoes import Officeshoes
from planetasport import PlanetaSport
from shoppster import Shoppster
from spcprodavnica import SpcProdavnica
from sportvision import Sportvision
from tehnomedia import Tehnomedia
from tehnomanija import Tehnomanija
from temu import Temu
from uradisam import Uradisam
from vitapur import Vitapur
from vulkan import Vulkan
from wobyhaus import Wobyhaus

FLOWS = [
    # sitelist/sitelist.txt (top 50 on ranglista.rs)
    Limundo(), Kupindo(), Bigbang(), Ananas(), Kliklak(), Eplaneta(), Tehnomedia(),
    Gigatron(),
    Dm(), Shoppster(), Vulkan(), Sportvision(), Buzzsneakers(), Legend(),
    Obucametro(), Matis(), Uradisam(), Aksa(), Jasmin(), Delfi(),
    Formaideale(), Avangardia(), Alexandar(), Officeshoes(), Wobyhaus(),
    Laguna(), Bomar(), Dexy(), Jysk(),
    EtSport(), SpcProdavnica(), MalaSrpskaProdavnica(), Inshop(),
    # former Cloudflare-blocked stores (persistent real-Chrome session)
    PlanetaSport(), Lilly(), LcWaikiki(), ApotekaSrbotrade(), Tehnomanija(),
    Benu(), Vitapur(), Gamecentar(), DrMax(), Decathlon(), Maxi(),
    # additional stores outside the current top 50
    Temu(), Aliexpress(), Bazzar(), Coolshop(), Ekupi(),
]

if __name__ == "__main__":
    pregled.main(FLOWS)
