# -*- coding: utf-8 -*-
"""
RecommenderSystem.py : 2n lliurament - recomanació d'imatges amb vectors CLIP
Fase 2: find_similar_images()      -> les k imatges més semblants a una de donada
Fase 3: find_transition_prompts()  -> prompts que connecten dues imatges
estructura: llistes paral·leles (posició -> nom, vector, signatura), diccionaris
            (nom -> posició, nom -> veïns ja calculats), una signatura binària
            per imatge (un enter de 512 bits) per filtrar candidats molt de pressa
            i un graf de similitud amb llistes d'adjacència (Fase 3), que es
            recorre amb Dijkstra i una cua de prioritat (heapq).

Idea clau: els vectors es guarden amb llargada 1. Aleshores la distància euclidiana d
i la similitud del cosinus van lligades (cos = 1 - d*d/2): com més a prop, més semblants.
Així podem comparar amb math.dist, que està fet en C i és molt més ràpid que
multiplicar i sumar 512 números amb un bucle de Python.
"""

import os
import json
import math
import time
import heapq
from datetime import datetime
from itertools import repeat


# Compta quants bits valen 1 en un enter
if hasattr(int, "bit_count"):
    count_bits = int.bit_count                  # Python 3.10 o superior
else:
    def count_bits(number):
        return bin(number).count("1")


class Gallery:
    """Galeria mínima per retornar resultats: l'important és l'atribut 'images'."""

    def __init__(self):
        self.gallery_name = ""
        self.description = ""
        self.created_date = datetime.now().strftime("%Y-%m-%d")
        self.images = []            # llista de noms d'imatge, en ordre


class RecommenderSystem:

    CANDIDATES = 500        # imatges que passen el filtre ràpid i es comparen de forma exacta
    STORED = 10             # veïns que deixem calculats per cada imatge a preprocess()
    TIME_BUDGET = 420       # segons màxims de preparació (el límit de Gradescope és 600)
    THRESHOLD = 0.7         # Fase 3: dues imatges són veïnes al graf si el seu cosinus arriba aquí

    def __init__(self, vectors_path: str, image_data=None, image_id=None):
        self.start_time = time.time()
        self.vectors_path = vectors_path
        self.image_data = image_data
        self.image_id = image_id

        # Llegim el JSON: {"vectors": {nom: {"image_embedding": [...], "text_embedding": [...]}}}
        with open(vectors_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if "vectors" in data:
            data = data["vectors"]

        # Tres estructures que van juntes: la imatge número i té nom names[i] i vector vectors[i]
        self.names = []             # posició -> nom (nom de l'arxiu sense ".png")
        self.position = {}          # nom -> posició
        self.vectors = []           # posició -> vector d'imatge de llargada 1 (tupla de 512 floats)
        for name, entry in data.items():
            vector = entry
            if isinstance(entry, dict):
                vector = entry.get("image_embedding")
            if not vector:
                continue
            norm = math.sqrt(sum([x * x for x in vector]))
            if norm == 0:
                norm = 1.0
            self.position[name] = len(self.names)
            self.names.append(name)
            self.vectors.append(tuple([x / norm for x in vector]))

        self.signatures = None          # posició -> signatura binària (es crea a preprocess)
        self.neighbors = {}             # nom -> llista dels noms més semblants, ja ordenada
        self.prompts = None             # posició -> prompt (només les imatges que en tenen)
        self.prompt_positions = None    # posicions de les imatges amb prompt...
        self.prompt_vectors = None      # ...i els seus vectors, en el mateix ordre
        self.graph = {}                 # Fase 3: posició -> llista de (posició veïna, cost)

    def preprocess(self):
        # Tota la feina pesada es fa aquí (no puntua): després cada consulta és quasi immediata
        self.build_signatures()
        self.load_prompts()

        # Fase 2: deixem calculats els veïns de TOTES les imatges
        for position, name in enumerate(self.names):
            if time.time() - self.start_time > self.TIME_BUDGET:
                break       # màquina molt lenta: la resta es calcularà quan es demani
            self.neighbors[name] = self.nearest(position, self.STORED)

        # Fase 3: deixem construït el graf de similitud
        self.build_graph()

    def build_signatures(self):
        # Signatura d'una imatge: 1 bit per dimensió, que val 1 si el valor està per sobre
        # de la mitjana d'aquella dimensió. Dues imatges semblants tenen quasi tots els bits iguals.
        count = len(self.vectors)
        means = [sum(column) / count for column in zip(*self.vectors)]
        self.signatures = []
        for vector in self.vectors:
            bits = 0
            for value, mean in zip(vector, means):
                bits = bits * 2 + (value > mean)        # afegim un bit pel final
            self.signatures.append(bits)

    def nearest(self, position, k):
        # Retorna els noms de les k imatges més semblants a la de 'position' (sense ella mateixa)

        # 1. Filtre ràpid: distància de Hamming = quants bits canvien entre dues signatures.
        #    XOR deixa a 1 els bits diferents i count_bits els compta (uns 80 ns per imatge).
        signature = self.signatures[position]
        hamming = [count_bits(signature ^ other) for other in self.signatures]
        order = sorted(range(len(hamming)), key=hamming.__getitem__)
        candidates = order[:max(self.CANDIDATES, 20 * k)]

        # 2. Comparació exacta, només amb els candidats: els ordenem per distància real
        vector = self.vectors[position]
        vectors = self.vectors
        exact = [(math.dist(vector, vectors[other]), other) for other in candidates if other != position]
        exact.sort()
        return [self.names[other] for distance, other in exact[:k]]

    @staticmethod
    def cosine_similarity(vec_a, vec_b):
        # Similitud del cosinus entre dos vectors: 1 = iguals, 0 = no relacionats, -1 = oposats
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = sum(a * a for a in vec_a) ** 0.5
        norm_b = sum(b * b for b in vec_b) ** 0.5
        return dot / (norm_a * norm_b) if norm_a and norm_b else 0.0

    def to_name(self, uuid):
        # Les consultes arriben amb el nom de l'arxiu sense ".png" (la clau del JSON).
        # Si ens passen un UUID dels nostres (el d'ImageID), el traduïm amb ImageData.
        if uuid in self.position:
            return uuid
        if self.image_data is not None:
            file = self.image_data.get_filename(uuid)
            if file is not None:
                name = os.path.splitext(os.path.basename(file))[0]
                if name in self.position:
                    return name
        return None

    def find_similar_images(self, query_uuid: str, k: int = 10) -> Gallery:
        # FASE 2: galeria amb les k imatges més semblants, de més a menys semblant
        gallery = Gallery()
        gallery.gallery_name = "Similars a " + str(query_uuid)
        name = self.to_name(query_uuid)
        if name is None or k <= 0:
            return gallery

        stored = self.neighbors.get(name)
        if stored is not None and k <= len(stored):
            gallery.images = stored[:k]             # ja calculat a preprocess(): O(1)
        else:
            if self.signatures is None:
                self.build_signatures()
            gallery.images = self.nearest(self.position[name], k)
        return gallery

    def load_prompts(self):
        # Fase 3: apuntem quines imatges tenen prompt (són els nodes del graf)
        if self.image_data is None:
            return
        self.prompts = {}
        for uuid in self.image_data.get_uuids():
            name = os.path.splitext(os.path.basename(self.image_data.get_filename(uuid)))[0]
            prompt = self.image_data.get_prompt(uuid)
            if name in self.position and prompt is not None and prompt != "None":
                self.prompts[self.position[name]] = prompt
        self.prompt_positions = list(self.prompts)
        self.prompt_vectors = [self.vectors[position] for position in self.prompt_positions]

    def build_graph(self):
        # Graf de similitud de la Fase 3:
        #   nodes   = imatges amb prompt
        #   arestes = parelles d'imatges amb cos >= THRESHOLD
        #   cost    = 1 - cos (com més s'assemblen, més barat és passar de l'una a l'altra)
        # Es guarda com a llistes d'adjacència [(cost, veïna), ...] ordenades de la més
        # barata a la més cara. Cada parella d'imatges es mira un sol cop (i < j).
        if self.prompts is None:
            return
        limit = math.sqrt(2 - 2 * self.THRESHOLD)       # cos >= llindar  <=>  distància <= limit
        nodes = self.prompt_positions
        vectors = self.prompt_vectors
        graph = {node: [] for node in nodes}
        for i, node in enumerate(nodes):
            if time.time() - self.start_time > self.TIME_BUDGET:
                return      # màquina molt lenta: les arestes es calcularan quan facin falta
            edges = graph[node]
            distances = map(math.dist, repeat(vectors[i]), vectors[i + 1:])
            for other, distance in zip(nodes[i + 1:], distances):
                if distance <= limit:
                    cost = distance * distance / 2          # = 1 - cos
                    edges.append((cost, other))
                    graph[other].append((cost, node))
        for edges in graph.values():
            edges.sort()
        self.graph = graph

    def edges(self, position):
        # Arestes que surten d'una imatge: [(cost, veïna), ...] de la més barata a la més cara
        found = self.graph.get(position)
        if found is None:
            # No és al graf precalculat: les busquem ara i les guardem
            limit = math.sqrt(2 - 2 * self.THRESHOLD)
            distances = map(math.dist, repeat(self.vectors[position]), self.prompt_vectors)
            found = []
            for other, distance in zip(self.prompt_positions, distances):
                if distance <= limit and other != position:
                    found.append((distance * distance / 2, other))
            found.sort()
            self.graph[position] = found
        return found

    def shortest_path(self, start, end):
        # Dijkstra amb cua de prioritat: camí de cost total mínim de start a end.
        # Retorna la llista de posicions del camí, o None si no estan connectades.
        last_step = {}
        if end not in self.prompts:
            # Destí sense prompt: no és cap node del graf, hi entrem amb aquestes arestes
            last_step = {other: cost for cost, other in self.edges(end)}

        cost_to = {start: 0.0}      # millor cost conegut fins a cada node
        previous = {}               # node -> node anterior en el millor camí
        closed = set()              # nodes que ja tenen el cost definitiu
        best = math.inf             # cost del millor camí trobat fins ara cap al destí
        heap = [(0.0, start)]
        while heap:
            cost, node = heapq.heappop(heap)
            if node in closed:
                continue
            closed.add(node)
            if node == end:
                break
            if node in last_step and cost + last_step[node] < best:
                best = cost + last_step[node]
                cost_to[end] = best
                previous[end] = node
                heapq.heappush(heap, (best, end))
            for step, other in self.edges(node):
                new_cost = cost + step
                if new_cost >= best:
                    break           # la resta d'arestes són més cares: ja no poden millorar el camí
                if other not in cost_to or new_cost < cost_to[other]:
                    cost_to[other] = new_cost
                    previous[other] = node
                    heapq.heappush(heap, (new_cost, other))
                    if other == end:
                        best = new_cost

        if end not in closed:
            return None
        path = [end]
        while path[-1] != start:
            path.append(previous[path[-1]])
        path.reverse()
        return path

    def find_transition_prompts(self, uuid_1: str, uuid_2: str) -> list:
        # FASE 3: prompts del camí que va de la primera imatge a la segona.
        # Cada pas salta a una imatge semblant a l'anterior (aresta del graf) i el camí
        # triat és el de cost total mínim, és a dir, la transició més suau possible.
        if self.prompts is None:
            self.load_prompts()
        name_1 = self.to_name(uuid_1)
        name_2 = self.to_name(uuid_2)
        if name_1 is None or name_2 is None or self.prompts is None:
            return []

        start = self.position[name_1]
        end = self.position[name_2]
        if start == end:
            return [self.prompts.get(start, "None")]

        path = self.shortest_path(start, end)
        if path is None:
            path = [start, end]         # no hi ha camí: només origen i destí
        return [self.prompts.get(position, "None") for position in path]

    def __str__(self):
        return "RecommenderSystem: " + str(len(self.names)) + " vectors"
