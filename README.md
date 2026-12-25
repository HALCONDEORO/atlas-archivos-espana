# Atlas de Archivos Históricos de España

Find where a historical source for a place in Spain might be held, what reference to ask for, and how to consult it. The goal is to make that route clear for any place and period in Spain.

[Open the public map](https://halcondeoro.github.io/atlas-archivos-espana/) · [Read the user guide (Spanish)](GUIA.md)

![Illustration: a place and date lead to an archive reference and a way to consult the source](assets/atlas-cover.svg)

## What the map covers

The atlas lists references to historical sources, including household registers, military recruitment records, electoral lists, and town council minutes. Search by place, record type, access, and year where the description supports it. Entries distinguish an individual record, a series, or a collection, and show whether the link opens an inventory, a catalogue record, or another way to consult the source.

Coverage is partial and growing, with more municipal detail for Murcia and Alicante. A missing entry does not mean there are no records. Present-day boundaries, historical jurisdictions, and the place that holds the records may differ. A catalogue entry or a viewer does not prove a family relationship.

## Data and development

- [`fuentes.json`](fuentes.json) holds references, source links, and verification dates. The atlas does not host original records, document images, or family tree data.
- [Murcia, segundo corte](MURCIA-CORTE-02.md) records the pilot's twenty gaps and four verification queries separately from catalogue entries and counts.
- The [territorial attribution](AVISO-INE.md) explains the INE lists behind the coverage counts.
- The [proposed Toolkit contract](INTEGRACION-TOOLKIT.md) describes how to read a reviewed snapshot locally. It does not change the family tree, and it is not a claim that the integration has shipped.

To verify the generated map, run `python3 scripts/generar.py --check`. To run the tests, use `python3 -m unittest discover -s tests`.
