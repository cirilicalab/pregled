"""Run the Pregled automation for every known store.

Run:  .venv/bin/python src/run.py
Exits 0 only if every store produced a reliable score card.
"""

import pregled
from aksa import Aksa
from alexandar import Alexandar
from aliexpress import Aliexpress
from ananas import Ananas
from avangardia import Avangardia
from bazzar import Bazzar
from bigbang import Bigbang
from bomar import Bomar
from buzzsneakers import Buzzsneakers
from coolshop import Coolshop
from delfi import Delfi
from dm import Dm
from ekupi import Ekupi
from eplaneta import Eplaneta
from formaideale import Formaideale
from gigatron import Gigatron
from jasmin import Jasmin
from kliklak import Kliklak
from laguna import Laguna
from legend import Legend
from matis import Matis
from obucametro import Obucametro
from officeshoes import Officeshoes
from shoppster import Shoppster
from sportvision import Sportvision
from tehnomedia import Tehnomedia
from temu import Temu
from uradisam import Uradisam
from vulkan import Vulkan
from wobyhaus import Wobyhaus

FLOWS = [
    # sitelist/sitelist.txt (top 50 on ranglista.rs)
    Bigbang(), Ananas(), Kliklak(), Eplaneta(), Tehnomedia(), Gigatron(),
    Dm(), Shoppster(), Vulkan(), Sportvision(), Buzzsneakers(), Legend(),
    Obucametro(), Matis(), Uradisam(), Aksa(), Jasmin(), Delfi(),
    Formaideale(), Avangardia(), Alexandar(), Officeshoes(), Wobyhaus(),
    Laguna(), Bomar(),
    # additional stores outside the current top 50
    Temu(), Aliexpress(), Bazzar(), Coolshop(), Ekupi(),
]

if __name__ == "__main__":
    pregled.main(FLOWS)
