"""LAAST: Dilden Bağımsız Soyut Sözdizimi Ağacı katmanı.

    model.py     ortak şema (LModule, LType, LFunction, LReference ...)
    adapters/    dil başına Tree-sitter -> LAAST çevirmenleri
    builder.py   klasör tarama
    linker.py    LAAST -> graf düğümleri ve ilişkileri
    serialize.py JSON'a dönüştürme
"""
