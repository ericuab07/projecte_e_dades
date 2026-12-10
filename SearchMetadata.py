# -*- coding: utf-8 -*-
"""
SearchMetadata.py : Func6 - cercar imatges per metadades
Cada cerca retorna una llista d'UUID (pot ser buida).
estructura: cap de pròpia. Les cerques de prompt consulten l'índex invertit de
            ImageData (diccionari subcadena -> llista d'UUID); la resta recorre ImageData.
"""


class SearchMetadata:

    def __init__(self, image_data):
        # Crear el cercador és O(1): l'índex ja el manté ImageData mentre carrega les imatges
        self.data = image_data

    def prompt(self, sub):
        sub = str(sub)
        index = getattr(self.data, "prompt_index", None)
        max_sub = getattr(self.data, "MAX_SUB", 0)

        # Cas ràpid: si 'sub' només té lletres i xifres, segur que cau dins d'una sola
        # paraula del prompt, i l'índex ja té la llista feta -> una consulta al diccionari.
        if index is not None and len(sub) <= max_sub and sub.isascii() and sub.isalnum():
            return list(index.get(sub, []))     # còpia, per no deixar modificar l'índex

        # Cas general (espais, comes, accents...): recorrem tots els prompts
        return self.search(self.data.get_prompt, sub)

    def model(self, sub):
        return self.search(self.data.get_model, sub)

    def seed(self, sub):
        return self.search(self.data.get_seed, sub)

    def cfg_scale(self, sub):
        return self.search(self.data.get_cfg_scale, sub)

    def steps(self, sub):
        return self.search(self.data.get_steps, sub)

    def sampler(self, sub):
        return self.search(self.data.get_sampler, sub)

    def date(self, sub):
        return self.search(self.data.get_created_date, sub)

    def generated(self, sub):
        return self.search(self.data.get_generated, sub)

    def dimensions(self, width, height):
        # Si ens passen alguna cosa que no és un número, no pot coincidir cap imatge
        try:
            wanted = (int(width), int(height))
        except (ValueError, TypeError):
            return []

        result = []
        for uuid in self.data.get_uuids():
            if self.data.get_dimensions(uuid) == wanted:
                result.append(uuid)
        return result

    def and_operator(self, list1, list2):
        # Imatges que són a les dues llistes (en l'ordre de list1, sense repetir)
        # Fem servir conjunts (set) perquè mirar si un element hi és costa O(1)
        in_list2 = set(list2)
        seen = set()
        result = []
        for uuid in list1:
            if uuid in in_list2 and uuid not in seen:
                seen.add(uuid)
                result.append(uuid)
        return result

    def or_operator(self, list1, list2):
        # Imatges que són a una llista o a l'altra (sense repetir, en ordre d'aparició)
        # Un diccionari no admet claus repetides i recorda l'ordre en què s'han afegit
        return list(dict.fromkeys(list(list1) + list(list2)))

    def search(self, get_field, sub):
        # Funció auxiliar: recorre totes les imatges i guarda les que contenen 'sub'
        # get_field és la funció que dóna el camp (get_prompt, get_model...)
        sub = str(sub)
        result = []
        for uuid in self.data.get_uuids():
            value = get_field(uuid)
            # Els camps buits ("None") i les imatges sense dades no compten
            if value is None or value == "None":
                continue
            if sub in str(value):
                result.append(uuid)
        return result

    def __str__(self):
        return "SearchMetadata: " + str(len(self.data)) + " imatges"
