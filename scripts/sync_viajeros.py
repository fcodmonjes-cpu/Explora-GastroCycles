#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sync_viajeros.py — publica en Firebase los viajeros en casa con sus dietas,
alergias y restricciones, agrupados por habitación. Alimenta el módulo
"Viajeros" del ATA Handbook (el reemplazo digital del corcho de tarjetas).

Fuentes reales (fase 2): PGO, un portal web. El script inicia sesión con
Playwright y lee las tablas HTML de los reportes del día:
  · Reporte "Dietas"      → hab, nombre, edad, nac, grupo, observaciones
  · "Reporte Geos" diario → hab, viajero, nac, IN/OUT, edad, excursión, grupo
  Ver la sección "Fase 2 · PGO" abajo. El resto del pipeline
  (cruce → normalización → doc Firebase) es el mismo que el seed.

Fase 1 (actual): SEED_ROWS — transcripción manual de los reportes REALES del
día (2026-07-29). El roster completo (hab, nombre, edad, nac, grupo, IN/OUT)
sale del "Reporte Geos" del 29-07; las observaciones de dieta/alergia se cruzan
por nombre desde el reporte "Dietas" del mismo día y se pegan verbatim sobre el
viajero que corresponde. Mientras no llegue el link del Excel (fase 2), este
bloque se reemplaza a mano con el reporte de cada día. 48 habs · 101 viajeros.

Escribe UN solo doc (sobrescrito por cada sync, como staffing):

  viajeros/current = {
    date: "YYYY-MM-DD",            ← fecha del reporte
    manana: "YYYY-MM-DD"?,         ← día de rdeM/outAtM (sólo corridas de tarde-noche)
    updatedAt: <ms epoch>,
    source: "seed" | "excel",
    habs: { "01": [ { id, pid, nombre, edad, nac, nacName?, grupo,
                      exp: { txt, turno }?,           ← exploración de HOY
                      historia: [ {n, t, d} ]?,       ← lo que ya hizo (turno + DD-MM)
                      historiaTxt: "…"?,              ← crudo, si no se pudo parsear
                      rde: { h: "08:00", n }?,        ← salida AM del RDE (rush desayuno)
                      rdeM: { h, n }?, outAtM?,      ← lo mismo para `manana` (rush desde las 22:00)
                      in: "YYYY-MM-DD", out: "YYYY-MM-DD",
                      tags: ["alergia-mariscos", ...],   ← taxonomía canónica
                      obs: "texto original del reporte",
                      foto: <url|ausente> }, ... ], ... }
  }

Taxonomía canónica de tags (compartida con la app — ver VJ_TAGS en index.html):
  alergia-{mariscos,gluten,lactosa,sesamo,pescado,ajo,frutos-secos,frutillas,pina,
           cilantro,quinoa,trufa,champinones,pollo}
  dieta-{vegetariana,vegana,pescetariana,sin-gluten,sin-lactosa,sin-cerdo,
         sin-carnes-rojas,sin-cordero,sin-mariscos,sin-pescado,sin-fritura,
         sin-azucar}
  cond-{diabetico,embarazada}
"niño" no es tag: la app lo deriva de edad ≤ 12.

Secrets requeridos solo para escribir (GitHub → Settings → Secrets → Actions):
  FIREBASE_KEY → contenido completo del JSON de la service account

Modos:
  python scripts/sync_viajeros.py --seed                 → escribe el seed en Firebase
  python scripts/sync_viajeros.py --from-pgo [--date D]  → login en PGO + reportes del día y escribe (fase 2)
  python scripts/sync_viajeros.py --debug                → imprime resumen, no escribe
  python scripts/sync_viajeros.py --emit-json out.json   → dump del doc (dev local)
  python scripts/sync_viajeros.py --explore --introspect         → lista las queries GraphQL del backend de PGO
  python scripts/sync_viajeros.py --explore                     → perfila los reportes NUEVOS (arrival/birthday/comedor) sin escribir nada
  python scripts/sync_viajeros.py --explore arrival             → sólo uno (o "arrival,comedor")
  python scripts/sync_viajeros.py --explore exploraciones       → ¿por dónde salen las exploraciones del viajero? (sondeo, no escribe)
  python scripts/sync_viajeros.py --from-pgo --dump-html --debug → guarda el HTML de PGO para ajustar selectores
  python scripts/sync_viajeros.py --from-pgo --trace-net --debug → lista las llamadas XHR de la SPA (descubrir API)
  (combinables: --from-pgo --debug lee PGO y muestra el resumen sin tocar Firebase;
   --date YYYY-MM-DD elige la fecha del reporte, por defecto hoy)
"""

import json, os, re, sys, time, datetime, unicodedata

DB_URL = "https://explora-cafe-orders-default-rtdb.firebaseio.com"

REPORT_DATE = "2026-07-29"   # fecha nominal del seed (día del Reporte Geos)


# ── Roster real del día ───────────────────────────────────────────────────────
# (hab, nombre, edad, nac, grupo, in, out, observación textual del reporte)
# Roster (hab/nombre/edad/nac/grupo/IN-OUT) desde el "Reporte Geos" 29-07-2026;
# las observaciones se cruzan por nombre desde el reporte "Dietas" del mismo día
# y se pegan verbatim (mayúsculas y mezcla ES/EN tal como llegan) para que la
# normalización obs_to_tags() trabaje sobre el texto original. Los viajeros sin
# fila en Dietas quedan con obs "" (sin restricción alimentaria informada).

SEED_ROWS = [
    ('02', 'Maia Nusynkier', 10, 'ARGE', 'NUSYNKIER', '2026-07-26', '2026-08-01', ''),
    ('02', 'Tobias Nusynkier', 8, 'ARGE', 'NUSYNKIER', '2026-07-26', '2026-08-01', ''),
    ('03', 'Mariela Colorado', 48, 'ARGE', 'NUSYNKIER', '2026-07-26', '2026-08-01', ''),
    ('03', 'Hernan Nusynkier', 48, 'ARGE', 'NUSYNKIER', '2026-07-26', '2026-08-01', ''),
    ('04', 'Veronica Maranhao Machado Guimaraes', 59, 'BRAZ', 'MACHADO', '2026-07-26', '2026-08-01', ''),
    ('04', 'Rafaela Machado Borges De Miranda', 26, 'BRAZ', 'MACHADO', '2026-07-26', '2026-08-01', ''),
    ('05', 'Nilson Candido De Oliveira Faria', 76, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('05', 'Lucila Maria Furlan', 72, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('06', 'Jose Roldao De Almeida Souza', 78, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('06', 'Diva Helena Furlan', 77, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('07', 'Joao Lobo Hadad Bastos', 16, 'BRAZ', 'PEREIRA', '2026-07-25', '2026-07-30', ''),
    ('07', 'Renata Pereira Lobo E Silva', 48, 'BRAZ', 'PEREIRA', '2026-07-25', '2026-07-30', ''),
    ('08', 'Marcos Vinicius Santana Dias', 50, 'BRAZ', 'TAVARES', '2026-07-26', '2026-07-31', ''),
    ('08', 'Karina Rachel Tavares Santos', 47, 'BRAZ', 'TAVARES', '2026-07-26', '2026-07-31', ''),
    ('09', 'Leonardo Tavares Santos Dias', 14, 'BRAZ', 'TAVARES', '2026-07-26', '2026-07-31', ''),
    ('09', 'Manuela Tavares Santos Dias', 15, 'BRAZ', 'TAVARES', '2026-07-26', '2026-07-31', ''),
    ('10', 'Robert Shoiti Seichi', 57, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-30', ''),
    ('10', 'Leila Maria Furlan', 70, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-30', ''),
    ('11', 'Daniella Posselt Furlan', 9, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('11', 'Rafaella Furlan Villares', 12, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('11', 'Isabella Furlan Villares', 15, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('12', 'Gabriella Furlan Villares', 53, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('12', 'Caio Weil Villares', 54, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('13', 'Elisangela Marcondes Dos Santos Fusaro', 46, 'BRAZ', 'MARCONDES', '2026-07-27', '2026-07-30', ''),
    ('13', 'Eduardo Fusaro', 44, 'BRAZ', 'MARCONDES', '2026-07-27', '2026-07-30', ''),
    ('13', 'Mariana Marcondes Fusaro', 11, 'BRAZ', 'MARCONDES', '2026-07-27', '2026-07-30', ''),
    ('14', 'Alice Marcondes Fusaro', 16, 'BRAZ', 'MARCONDES', '2026-07-27', '2026-07-30', ''),
    ('14', 'Maria Eduarda Marcondes Fusaro', 19, 'BRAZ', 'MARCONDES', '2026-07-27', '2026-07-30', ''),
    ('15', 'Luc Brentener', 54, 'LUXE', 'BRENTENER', '2026-07-26', '2026-07-29', ''),
    ('15', 'Tessy Weber', 50, 'LUXE', 'BRENTENER', '2026-07-26', '2026-07-29', ''),
    ('16', 'Joao Santos Almeida', 20, 'BRAZ', 'LOPEZ', '2026-07-25', '2026-07-30', ''),
    ('16', 'Tomaz Santos Almeida', 20, 'BRAZ', 'LOPEZ', '2026-07-25', '2026-07-30', ''),
    ('17', 'Sueli Fatima Santos Almeida', 61, 'BRAZ', 'LOPEZ', '2026-07-25', '2026-07-30', ''),
    ('17', 'Walter Lopez De Almeida', 71, 'BRAZ', 'LOPEZ', '2026-07-25', '2026-07-30', ''),
    ('18', 'Dmitry Ermolaev', 56, 'RUSS', 'TROFIMOV', '2026-07-27', '2026-07-29', ''),
    ('19', 'Adriana Sandra Milena Daza Gil', 50, 'CHIL', 'DAZA', '2026-07-24', '2026-07-29', ''),
    ('19', 'Patricio Esteban Maraboli Valenzuela', 44, 'CHIL', 'DAZA', '2026-07-24', '2026-07-29', ''),
    ('21', 'Gabriela Muniz Barreto', 47, 'BRAZ', 'CAROSELLA', '2026-07-23', '2026-07-29', ''),
    ('22', 'Igor Pichkalev', 58, 'RUSS', 'TROFIMOV', '2026-07-27', '2026-07-29', ''),
    ('23', 'Nikolay Veselovskiy', 59, 'RUSS', 'TROFIMOV', '2026-07-27', '2026-07-29', ''),
    ('24', 'Karolina Litvintseva', 39, 'RUSS', 'TROFIMOV', '2026-07-27', '2026-07-29', 'ALERGIA AL POLLO. Alergias: POLLO'),
    ('24', 'Alexey Trofimov', 56, 'RUSS', 'TROFIMOV', '2026-07-27', '2026-07-29', ''),
    ('25', 'Julio Cesar Mazzetto Junior', 68, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('25', 'Cidalia Maria Mazzetto', 71, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('26', 'Eduardo Furlan Villares', 23, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('26', 'Felipe Furlan Villares', 21, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('27', 'Luiz Fernando Furlan', 80, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('28', 'Giulia Ellis Ramalho', 15, 'BRAZ', 'GALANTE', '2026-07-28', '2026-07-30', ''),
    ('28', 'Max Schwarz', 14, 'BRAZ', 'GALANTE', '2026-07-28', '2026-07-30', ''),
    ('28', 'Patrizia Galante', 78, 'ITAL', 'GALANTE', '2026-07-28', '2026-07-30', ''),
    ('29', 'Luis Ramirez Vera', 30, 'PARA', 'CEUPPENS', '2026-07-27', '2026-07-30', ''),
    ('29', 'Blanca Irene Ceuppens Rios', 31, 'PARA', 'CEUPPENS', '2026-07-27', '2026-07-30', ''),
    ('30', 'Lara Haddad Kairalla', 41, 'BRAZ', 'FUAD', '2026-07-24', '2026-07-30', ''),
    ('30', 'Luciano Fuad Kairalla', 40, 'BRAZ', 'FUAD', '2026-07-24', '2026-07-30', 'LIBRE DE LACTOSA - SOLO COME QUESO SIN LACTOSA. Requerimientos alimentarios: Libre de Lactosa'),
    ('31', 'Maria Cecilia Cavalcante Ciampolini', 72, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('32', 'Francesca Carosella Aldrovandi', 14, 'ITAL', 'CAROSELLA', '2026-07-23', '2026-07-29', 'VEGETARIANA COME PESCADO. Requerimientos alimentarios: Vegetariana'),
    ('32', 'Letizia Rinaldini', 59, 'ITAL', 'MARENGO', '2026-07-29', '2026-08-01', ''),
    ('32', 'Gabriel Pires Demarchi', 15, 'BRAZ', 'CAROSELLA', '2026-07-23', '2026-07-29', ''),
    ('32', 'Enrico Bufalini', 59, 'ITAL', 'MARENGO', '2026-07-29', '2026-08-01', ''),
    ('33', 'Guilhermina Meggiolaro Paes De Azevedo', 17, 'BRAZ', 'MEGGIOLARO', '2026-07-27', '2026-08-02', ''),
    ('33', 'Leticia Meggiolaro Paes De Azevedo', 15, 'BRAZ', 'MEGGIOLARO', '2026-07-27', '2026-08-02', ''),
    ('34', 'Diego Quintas Paes De Azevedo', 49, 'BRAZ', 'MEGGIOLARO', '2026-07-27', '2026-08-02', ''),
    ('34', 'Daniella Meggiolaro Paes De Azevedo', 49, 'BRAZ', 'MEGGIOLARO', '2026-07-27', '2026-08-02', ''),
    ('35', 'Adriana Elisa Wilk', 52, 'BRAZ', 'WILK', '2026-07-26', '2026-07-29', 'ALERGIA A TRUFA Y PENICILINA'),
    ('35', 'Claudia Merlin', 55, 'ITAL', 'MARENGO', '2026-07-29', '2026-08-01', ''),
    ('35', 'Giovana Schallenberger', 52, 'BRAZ', 'WILK', '2026-07-26', '2026-07-29', ''),
    ('35', 'Emilio Marengo', 67, 'ITAL', 'MARENGO', '2026-07-29', '2026-08-01', ''),
    ('36', 'Cristianna Moreira Martins De Almeida', 53, 'BRAZ', 'INNECCO', '2026-07-26', '2026-07-30', ''),
    ('36', 'Eduardo Correa Innecco', 57, 'BRAZ', 'INNECCO', '2026-07-26', '2026-07-30', ''),
    ('37', 'Elisa Ibanez Bulnes', 44, 'CHIL', 'IBANEZ', '2026-07-27', '2026-07-31', ''),
    ('37', 'Leopoldine Hugues', 35, 'CHIL', 'IBANEZ', '2026-07-27', '2026-07-31', ''),
    ('38', 'Bernardo De Almeida Innecco', 20, 'BRAZ', 'INNECCO', '2026-07-26', '2026-07-30', 'ALERGIA CAMARONES'),
    ('38', 'Felipe Ruas Martins De Almeida', 31, 'BRAZ', 'INNECCO', '2026-07-26', '2026-07-30', ''),
    ('39', 'Charles Edward Shepperson Robottom', 59, 'ENGL', 'ROBOTTOM', '2026-07-28', '2026-07-31', ''),
    ('39', 'Matilda Victoria Robottom', 16, 'ENGL', 'ROBOTTOM', '2026-07-28', '2026-07-31', ''),
    ('39', 'Andrea Joan Robottom', 56, 'ENGL', 'ROBOTTOM', '2026-07-28', '2026-07-31', ''),
    ('40', 'Pedro Ospina Molina', 16, 'ECUA', 'OSPINA', '2026-07-29', '2026-08-01', ''),
    ('40', 'Juan Camilo Ospina Molina', 18, 'ECUA', 'OSPINA', '2026-07-29', '2026-08-01', ''),
    ('41', 'Joao Pedro Nogueira De Sa Santos Pereira', 8, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('41', 'Maria Clara Comparini Nogueira De Sa Santos Pereira', 41, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('42', 'Rosa Maria Dos Santos', 55, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('42', 'Luiz Eduardo Nogueira De Sá Santos Pereira', 4, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('43', 'Alondra Reyes Garza', 10, 'MEXI', 'GARZA', '2026-07-28', '2026-08-01', ''),
    ('43', 'Juan Carlos Reyes Oropeza', 51, 'MEXI', 'GARZA', '2026-07-28', '2026-08-01', ''),
    ('43', 'Guadalupe Arlette Garza Serrano', 47, 'MEXI', 'GARZA', '2026-07-28', '2026-08-01', ''),
    ('44', 'Pedro Ospina', 45, 'ECUA', 'OSPINA', '2026-07-29', '2026-08-01', ''),
    ('44', 'Paola Florencia Carosella', 53, 'ARGE', 'CAROSELLA', '2026-07-23', '2026-07-29', ''),
    ('44', 'Cayetana Ospina', 11, 'SPAI', 'OSPINA', '2026-07-29', '2026-08-01', ''),
    ('44', 'Ana Molina', 45, 'SPAI', 'OSPINA', '2026-07-29', '2026-08-01', ''),
    ('45', 'Laura Riehm', 55, 'CANA', 'RIEHM', '2026-07-28', '2026-08-01', ''),
    ('46', 'Gustavo Osorio Posselt Furlan', 4, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('46', 'Leonardo Osorio Posselt Furlan', 1, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('46', 'Heliene Reis Santos', 50, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('47', 'Luiz Gotardo Furlan', 42, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('47', 'Thais Posselt Furlan', 40, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', 'NO CHAMPIS. Requerimientos alimentarios: Vegetariana'),
    ('48', 'Maria Teresa Nogueira De Sá Santos Pereira', 10, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('48', 'Renato Junqueira Santos Pereira', 49, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('48', 'Marco Antonio Nogueira De Sá Santos Pereira', 6, 'BRAZ', 'NOGUEIRA', '2026-07-23', '2026-07-30', ''),
    ('49', 'Silvio Franca Torres', 80, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-30', ''),
    ('49', 'Vera Lucia Torres', 74, 'BRAZ', 'FURLAN', '2026-07-25', '2026-07-31', ''),
    ('50', 'Ilyas Mukhtarov', 58, 'RUSS', 'TROFIMOV', '2026-07-27', '2026-07-29', ''),
]


# ── Normalización de observaciones → tags canónicos ──────────────────────────
# La observación llega como texto libre en ES/EN/PT y mayúsculas irregulares.
# Se parte en fragmentos, cada fragmento se clasifica por MODO (alergia si
# menciona alergia/celiaquía/intolerancia; dieta si es preferencia/"no come")
# y por TEMA (qué alimento). El texto original se conserva verbatim en `obs`
# — los tags filtran, la observación completa manda en el detalle.

# Temas de alimento → (regex, slug canónico). Camarones/ostras/erizos caen
# bajo el paraguas "mariscos" para que el filtro responda la pregunta real
# del salón ("¿alérgicos a mariscos?"); el detalle específico queda en obs.
FOOD_TOPICS = [
    # Cefalópodos, moluscos y crustáceos entran todos al paraguas "mariscos":
    # la pregunta del salón es del grupo, el detalle exacto queda en obs.
    # "ALÉRGICA AL PULPO Y CALAMAR" quedaba sólo marcada para revisar, sin
    # chip de alergia — lo detectó el owner mirando una ficha en servicio.
    (r"MARISC|SEAFOOD|SHELLFISH|FRUTOS? DEL? MAR|F\. ?DEL? MAR|"
     r"PULPO|OCTOPUS|CALAMAR|CALAMARI|SQUID|JIBIA|SEPIA|CUTTLEFISH|\bLULAS?\b|"
     r"CAMARON|GAMBAS?|LANGOSTIN|SHRIMP|PRAWN|"
     r"LANGOSTA|LOBSTER|CANGREJO|JAIBA|CENTOLLA|\bCRABS?\b|"
     r"OSTRA|OSTION|VIEIRA|SCALLOP|ALMEJA|\bCLAMS?\b|MEJILLON|CHORITO|MUSSEL|"
     r"MACHAS?\b|\bLOCOS?\b|ABALONE|ERIZOS?|\bURCHIN\b|CARACOL|\bSNAILS?\b", "mariscos"),
    (r"GLUTEN|CELIAC",                       "gluten"),
    (r"LACTOS|LACTO\b|LACTEOS?|DAIRY",       "lactosa"),
    (r"SESAM",                               "sesamo"),
    (r"PESCADO|\bFISH\b",                    "pescado"),
    (r"\bAJO\b|GARLIC",                      "ajo"),
    (r"FRUTOS SECOS|NUEZ|NUECES|\bMANI\b|ALMENDRA|NUTS?\b", "frutos-secos"),
    (r"FRUTILLA|FRESA|STRAWBERR",            "frutillas"),
    (r"\bPINA\b|ANANA|PINEAPPLE|ABACAXI",    "pina"),
    (r"CILANTRO|CULANTRO|CORIANDER",         "cilantro"),
    (r"QUINOA|QUINUA",                       "quinoa"),
    (r"TRUFA|TRUFFLE|TARTUFO",               "trufa"),
    (r"CHAMPI|HONGO|SETA\b|MUSHROOM|COGUMELO|FUNGH", "champinones"),
    (r"\bPOLLO\b|CHICKEN|\bFRANGO\b",        "pollo"),
    # --- ampliación 2026-08-17, auditoría contra el reporte real de PGO ---
    # Pistacho y castaña de cajú entran al paraguas "frutos secos" por la misma
    # razón que camarón entra en mariscos: la pregunta del salón es del grupo;
    # el detalle exacto queda en obs, que se muestra completo.
    (r"PISTACH|CAJU|CASHEW|CASTANHA|CASTANA|ANACARDO|AVELLANA|HAZELNUT|PECAN|MACADAMIA", "frutos-secos"),
    (r"\bKIWI\b",                            "kiwi"),
    (r"TOMATE|TOMATO",                       "tomate"),
    (r"\bHUEVO\b|\bEGGS?\b|\bOVO\b",         "huevo"),
    (r"\bSOJA\b|\bSOYA\b|\bSOY\b",           "soja"),
    (r"\bCAFE\b|COFFEE",                     "cafe"),
    (r"PICANTE|\bAJI\b|SPICY|CHILI",         "picante"),
    (r"ALCOHOL|\bALCOOL\b",                  "alcohol"),
    (r"\bCEBOLLA\b|\bONION\b|\bCEBOLA\b",    "cebolla"),
    (r"PALTA|AGUACATE|AVOCADO",              "palta"),
    (r"\bMIEL\b|\bHONEY\b",                  "miel"),
    (r"\bAPIO\b|CELERY",                     "apio"),
    (r"MOSTAZA|MUSTARD",                     "mostaza"),
    (r"CITRIC|\bLIMON\b|NARANJA",            "citricos"),
    (r"\bMANGO\b",                           "mango"),
    (r"\bCEREZA\b|CHERRY",                   "cereza"),
    (r"\bMELON\b|\bSANDIA\b",                "melon"),
]

# Temas que siempre son dieta (preferencia) o condición, sin importar el modo.
DIET_TOPICS = [
    (r"VEGETARIAN",                          "vegetariana"),
    (r"VEGAN[OA]?\b",                        "vegana"),
    (r"PESCETARIAN|PESCATARIAN",             "pescetariana"),
    (r"CERDO|CHANCHO|\bPORK\b",              "sin-cerdo"),
    (r"CARNES? ROJAS?|RED MEAT|\bBEEF\b",    "sin-carnes-rojas"),
    (r"CORDERO|\bLAMB\b",                    "sin-cordero"),
    (r"FRITURA|FRITOS?\b|FRIED",             "sin-fritura"),
    (r"\bAZUCAR\b|\bSUGAR\b|SEM ACUCAR",     "sin-azucar"),
]
COND_TOPICS = [
    (r"DIABET",                              "diabetico"),
    (r"EMBARAZ|PREGNAN",                     "embarazada"),
]

# ALEG(IA) sin R y ALERJ con J son erratas reales del reporte de PGO. Sin
# contemplarlas, "ALEGIA PISTACHOS" se clasificaba como preferencia y no como
# ALERGIA — el chip salía ámbar en vez de rojo.
ALLERGY_MODE = re.compile(r"ALERG|ALEG[IU]|ALERJ|ALLERG|ALLERY|CELIAC|INTOLERAN|ANAFILA")
# Guard de negación: "I am not allergic to Gluten" NO es una alergia — sin esto
# el ALLERGY_MODE lo marcaría en rojo. La observación completa manda en el obs.
NEG_ALLERGY  = re.compile(r"NO ALERG|NOT ALLERGIC|NO SOY ALERG")
SPLIT_FRAGS  = re.compile(r"[;,·/]|\.\s|\n|\s[-–]\s|\sY\s|\sAND\s|\sE\s")
# Afirmación de consumo: "come pescado" (sí lo come) NO es evitación → no debe
# generar un tag "sin-pescado". Sólo aplica cuando el fragmento dice "come" sin
# ninguna marca de evitación; "no come", "libre de", "sin", "alergia" sí lo son
# ("vegetariana come pescado" = pescetariana; queda vegetariana + obs completa).
EATS_AFFIRM  = re.compile(r"\bCOME[NS]?\b")
AVOID_MARK   = re.compile(r"\bNO\b|LIBRE|\bSIN\b|EVITA|ALERG|INTOLER|CELIAC")


def _fold(s):
    """Mayúsculas sin tildes — 'Alergia al ajo' → 'ALERGIA AL AJO'."""
    return unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().upper()


# Etiquetas del propio reporte, no contenido. Si sacándolas no queda nada, la
# observación estaba vacía; si queda texto, ese texto DICE algo.
_OBS_ETIQUETAS = re.compile(
    r"OBSERVACIONES?|REQUERIMIENTOS? ALIMENTARIOS?|ALERGIAS?|COMENTARIOS?|"
    r"SIN RESTRICCIONES? ALIMENTICIAS?|SIN RESTRICCIONES?|NINGUNA|NINGUNO|N/?A", re.I)


def obs_significativa(obs):
    """¿La observación dice algo, más allá de sus propias etiquetas?"""
    t = _OBS_ETIQUETAS.sub(" ", _fold(obs))
    return len(re.sub(r"[^A-Z0-9]", "", t)) >= 3


def obs_to_tags(obs):
    """Texto libre → lista ordenada de tags canónicos (sin duplicados)."""
    tags = []
    if not obs:
        return tags
    for frag in SPLIT_FRAGS.split(_fold(obs)):
        frag = frag.strip()
        if not frag:
            continue
        allergy = bool(ALLERGY_MODE.search(frag)) and not NEG_ALLERGY.search(frag)
        affirm  = bool(EATS_AFFIRM.search(frag)) and not AVOID_MARK.search(frag)
        for rx, slug in FOOD_TOPICS:
            if re.search(rx, frag):
                if affirm:            # "come pescado" = sí lo come, no es restricción
                    continue
                tags.append(f"alergia-{slug}" if allergy else f"dieta-sin-{slug}")
        for rx, slug in DIET_TOPICS:
            if re.search(rx, frag):
                tags.append(f"dieta-{slug}")
        for rx, slug in COND_TOPICS:
            if re.search(rx, frag):
                tags.append(f"cond-{slug}")
    # Dedup conservando orden; si el mismo tema salió como alergia Y dieta
    # (p.ej. "Libre de Gluten - CELIACA"), la alergia gana y la dieta se cae.
    seen, out = set(), []
    for t in tags:
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
    for t in list(out):
        if t.startswith("alergia-") and f"dieta-sin-{t[8:]}" in seen:
            out.remove(f"dieta-sin-{t[8:]}")
    return out


# ── Construcción del doc ──────────────────────────────────────────────────────

# Firebase Realtime Database rechaza como clave: vacío y cualquier cosa con
# . $ # [ ] / o caracteres de control — devuelve 400 y NO escribe nada. La hab
# viene del reporte, así que una celda rara (vacía, "S/N", "12.A") tiraba abajo
# el sync entero. Pasó el 2026-08-07: PGO leyó las 71 filas y el PUT murió.
_FB_BAD_KEY = re.compile(r"[.$#\[\]/\x00-\x1f\x7f]")

def fb_key(valor, fallback="SIN HAB"):
    k = _FB_BAD_KEY.sub("", str(valor or "")).strip()
    return k or fallback


# ── Identidad del viajero para las notas ─────────────────────────────────────
# `id` (h{hab}-{i}) NO sirve como ancla: el índice se corre cada vez que alguien
# se va, y la hab cambia si al huésped lo mudan. Anclar por HABITACIÓN es peor
# todavía — es el error que ya nos mordió con las observaciones del comedor: el
# que llega hereda las notas del que se fue.
#
# `pid` es la persona: nombre sin tildes, en minúscula, con guiones. Estable
# ante mudanzas y ante cambios de orden, y cuando llega un huésped nuevo su pid
# simplemente no existe — la "limpieza al cambiar de ocupante" sale gratis, sin
# tener que detectar el recambio.
#
# Se calcula ACÁ y viaja dentro del doc. La app lo lee, no lo recalcula: dos
# implementaciones del mismo slug (uña en Python, otra en JS) divergen tarde o
# temprano y las notas se despegarían del huésped sin que nadie lo note.
def pid_de(nombre):
    base = norm_key(nombre)                      # sin tildes, minúscula
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")
    if base:
        return base
    # Nombre en alfabeto no latino (cirílico, chino, …): el slug queda vacío y
    # TODOS caerían en la misma clave, compartiendo notas entre desconocidos.
    # El hash del nombre original es único y estable. Hoy PGO entrega los
    # nombres transliterados, así que esto casi nunca corre — pero "casi" no
    # alcanza cuando lo que se comparte puede ser una restricción.
    import hashlib
    return "h" + hashlib.sha1(str(nombre or "").encode("utf-8")).hexdigest()[:12]


def build_doc(rows, date_str, source, horas=None, totales=None, comedor=None, cumples=None,
              nacnames=None, expl=None, rde=None, manana=None):
    habs = {}
    rde_ok = set()
    man = manana or {}
    # Homónimos simultáneos comparten notas. En un lodge de 90 personas es casi
    # imposible, pero "casi" no alcanza si alguien escribe una restricción: se
    # avisa para que se resuelva a mano en vez de fallar en silencio.
    vistos = {}
    for i, (hab, nombre, edad, nac, grupo, in_d, out_d, obs) in enumerate(rows):
        hab_ok = fb_key(hab)
        if hab_ok != str(hab or "").strip():
            print(f"[sync-viajeros] Aviso: hab '{hab}' no sirve como clave → '{hab_ok}'.")
        hab = hab_ok
        pid = pid_de(nombre)
        if pid in vistos and vistos[pid] != nombre:
            print(f"[sync-viajeros] ⚠ pid repetido '{pid}': «{vistos[pid]}» y «{nombre}» "
                  "compartirían notas.")
        vistos[pid] = nombre
        traveler = {
            "id":     f"h{hab}-{i}",
            "pid":    pid,
            "nombre": nombre,
            "edad":   edad,
            "nac":    nac,
            "grupo":  grupo,
            "in":     in_d,
            "out":    out_d,
            "tags":   obs_to_tags(obs),
            "obs":    obs.strip(),
            # revisar = la observación DICE algo que el script no supo mapear.
            # Es la red de seguridad: ampliar la taxonomía nunca va a alcanzar
            # (siempre aparece un alimento nuevo), pero esto garantiza que nada
            # se pierda EN SILENCIO. La app lo muestra en ámbar en vez de
            # pintar un tranquilizador "sin restricciones".
            **({"revisar": True} if (obs_significativa(obs) and not obs_to_tags(obs)) else {}),
            # "foto": <url> — hook para la cédula futura; ausente = avatar iniciales
        }
        # Horas REALES de movimiento (GraphQL reportInOut), por habitación: la
        # app las usa para contar quién está de verdad a esta hora en vez de
        # descontar desde medianoche a todo el que sale hoy. Se agregan sólo si
        # existen — el shape viejo (in/out por fecha) queda intacto.
        # OJO: la hora se aplica SÓLO a quien efectivamente se mueve hoy. Una
        # habitación se reocupa el mismo día (sale uno 07:00, entra otro 17:30);
        # cruzar por hab a secas le pegaba el outAt del que se fue al que recién
        # llegaba, y el intervalo quedaba invertido — esa persona no aparecía
        # presente en NINGÚN servicio.
        h = (horas or {}).get(hab) or {}
        if in_d and in_d != date_str:
            h = {k: v for k, v in h.items() if not k.startswith("in")}
        if out_d and out_d != date_str:
            h = {k: v for k, v in h.items() if not k.startswith("out")}
        if h.get("inAt"):
            traveler["inAt"]  = h["inAt"]
            traveler["inSrc"] = h.get("inSrc", "")
        if h.get("outAt"):
            traveler["outAt"]  = h["outAt"]
            traveler["outSrc"] = h.get("outSrc", "")
        cum = (cumples or {}).get(norm_key(nombre))
        if cum:
            traveler["cumple"] = cum      # 'DD-MM', sin año: la app compara el día
        # Nombre del país. `nac` es un código de 4 letras (BRAZ, LUXE) y la app
        # tiene cableadas 18 banderas: un código nuevo caía a texto crudo
        # ("POLA" sobre la ficha de un huésped). La query YA pedía
        # nationalityName y el script lo tiraba — guardarlo cuesta esto y le da
        # a la app un respaldo legible sin arriesgar una bandera equivocada.
        nn = (nacnames or {}).get(norm_key(nombre))
        if nn and nn.upper() != str(nac or "").upper():
            traveler["nacName"] = nn
        # Exploración del día e histórico, del Reporte Geos. Se copian tal cual
        # las claves que existan: si un día el formato cambia y sólo sobrevive
        # historiaTxt, la app igual tiene algo que mostrar.
        for k, v in ((expl or {}).get(norm_key(nombre)) or {}).items():
            traveler[k] = v
        for k in ("inFlightAt", "inFlight", "outFlightAt", "outFlight"):
            if h.get(k):
                traveler[k] = h[k]
        # Salida de la mañana según el RDE: {h:'08:00', n:'OL Quebradas'}.
        r = rde_de(rde, hab, nombre)
        if r:
            traveler["rde"] = r
            rde_ok.add(id(r))
        # Lo mismo para MAÑANA (rush desde las 22:00): rdeM + la hora del
        # checkout de mañana, sólo para quien efectivamente sale ese día.
        r = rde_de(man.get("rde"), hab, nombre)
        if r:
            traveler["rdeM"] = r
            rde_ok.add(id(r))
        hm = (man.get("horas") or {}).get(hab) or {}
        if out_d and out_d == man.get("date") and hm.get("outAt"):
            traveler["outAtM"] = hm["outAt"]
        habs.setdefault(hab, []).append(traveler)
    # Filas del RDE SIN habitación ("N/A"): el cruce por hab no las puede ver.
    # Se cruzan por nombre en todo el roster, y sólo si calzan con UNA persona
    # que todavía no tenga fila — dos "Maria" no se adivinan.
    todos = [tr for l in habs.values() for tr in l]
    for campo, filas in (("rde", rde), ("rdeM", man.get("rde"))):
        for h, l in (filas or {}).items():
            if re.fullmatch(r"\d+", str(h)):
                continue
            for pre, d in l:
                if id(d) in rde_ok or not pre:
                    continue
                cands = [tr for tr in todos if campo not in tr and
                         (norm_key(tr["nombre"]) == pre or norm_key(tr["nombre"]).startswith(pre + " "))]
                if len(cands) == 1:
                    cands[0][campo] = d
                    rde_ok.add(id(d))
    if rde:
        # Los que desayunan sin fila en el RDE no salen en la mañana: el rush
        # los cuenta aparte. Hab + hora de checkout, para cuadrar a mano.
        sin = [tr for tr in todos if "rde" not in tr and tr.get("in") != date_str]
        if sin:
            print(f"[sync-viajeros] RDE {date_str}: {len(sin)} en el lodge sin fila RDE — "
                  + ", ".join(sorted(f"hab {tr['id'][1:].split('-')[0]}"
                                     + (f" sale {tr['outAt'][11:16]}" if tr.get("outAt") else "")
                                     for tr in sin)))
    for dia, filas in ((date_str, rde), (man.get("date"), man.get("rde"))):
        sueltas = [(h, d) for h, l in (filas or {}).items() for _, d in l if id(d) not in rde_ok]
        if sueltas:
            # Una fila sin dueño es un viajero que no entra al rush: se avisa
            # en vez de perderlo en silencio.
            print(f"[sync-viajeros] ⚠ RDE {dia}: {len(sueltas)} filas sin cruzar con el roster: "
                  + ", ".join(f"hab {h} {d['h']}" for h, d in sueltas[:10]))
    doc_extra = {}
    if man.get("rde"):
        # Fecha a la que corresponden rdeM/outAtM. La app la compara con la
        # suya; no la deduce de `date` + 1.
        doc_extra["manana"] = man["date"]
    if comedor and comedor.get("grupos"):
        doc_extra["comedor"] = comedor
    if totales:
        # Contadores del propio PGO. No reemplazan el conteo por hora de la app
        # (que es el que envejece bien), pero sirven de contraste: si difieren
        # mucho, algo se está perdiendo en el cruce.
        doc_extra["pgoCounts"] = {k: v for k, v in totales.items() if v is not None}
    return {
        **doc_extra,
        "date":      date_str,
        # utcnow() devuelve un datetime NAIVE, y .timestamp() interpreta los
        # naive como hora LOCAL: corrido desde Chile el updatedAt salía +4h en
        # el futuro. En el runner de GitHub (UTC) daba bien de casualidad. Ahora
        # que la app usa este valor para el indicador de frescura, un timestamp
        # futuro haría que el punto de estado se escondiera solo.
        "updatedAt": int(datetime.datetime.now(datetime.timezone.utc).timestamp() * 1000),
        "source":    source,
        "habs":      habs,
    }


# ── Fase 2 · PGO (portal web) ────────────────────────────────────────────────
# Los reportes NO son un Excel de SharePoint: viven en PGO, una aplicación web.
# Los PDFs que se bajaban a mano son "Imprimir a PDF" del navegador (los meta
# dicen Title:PGO · Producer:Skia/PDF · Creator:…Edg…). Por eso la fase 2 inicia
# sesión en PGO con Playwright (Chromium headless), abre el "Reporte Geos" y
# "Dietas" del día y LEE LAS TABLAS HTML directamente (dato limpio, sin parsear
# PDF). El resto (cruce por nombre → build_doc → obs_to_tags → fb_put) es igual
# que el seed.
#
# Secrets (GitHub → Settings → Secrets and variables → Actions):
#   PGO_USER      → usuario de PGO
#   PGO_PASS      → contraseña de PGO
#   PGO_BASE_URL  → URL base de PGO (ej. https://pgo.ejemplo.com). Va como secret
#                   para no dejar el host interno en el repo.
#   FIREBASE_KEY  → (ya existente) service account de Firebase.
#
# Config de la UI de PGO — se confirma UNA vez contra el HTML real. Todo es
# sobrescribible por variable de entorno, así que se afina sin tocar el código.
# Para descubrir selectores/rutas cuando falten:
#   PGO_BASE_URL=… PGO_USER=… PGO_PASS=… \
#     python scripts/sync_viajeros.py --from-pgo --dump-html --debug
#   → guarda el HTML de login y de cada reporte en ./pgo-dump/ (no escribe Firebase).
#
# Rutas CONFIRMADAS con capturas del portal (2026-07-31):
#   https://www.pgo-explora.com/report-geos → Reporte Geos
#   https://www.pgo-explora.com/dietas      → Reporte Dietas
# (el navegador esconde el "www."; el DNS público sólo tiene el host con www)
# La FECHA NO viaja en la URL: es una SPA con un datepicker (formato DD-MM-YYYY)
# y un botón REFRESCAR. Por eso el script setea la fecha en el input y refresca,
# en vez de armar un link con querystring.
PGO_BASE_URL    = (os.environ.get("PGO_BASE_URL") or "https://www.pgo-explora.com").rstrip("/")
PGO_GEOS_PATH   = os.environ.get("PGO_GEOS_PATH")   or "/report-geos"
PGO_DIETAS_PATH = os.environ.get("PGO_DIETAS_PATH") or "/dietas"
# Reportes que todavía NO alimentan el doc: se leen sólo con --explore mientras
# se calibran los mapeos de columnas. Cuando cada uno entre al pipeline, pasa a
# usarse en pgo_fetch como los dos de arriba.
PGO_ARRIVAL_PATH  = os.environ.get("PGO_ARRIVAL_PATH")  or "/arrival-report"
PGO_BIRTHDAY_PATH = os.environ.get("PGO_BIRTHDAY_PATH") or "/birthday-report"
PGO_COMEDOR_PATH  = os.environ.get("PGO_COMEDOR_PATH")  or "/comedor"
# Reporte diario de exploración: la HORA de salida de la exploración AM de cada
# viajero. Es lo que alimenta el rush del desayuno (ver parse_rde).
PGO_RDE_PATH      = os.environ.get("PGO_RDE_PATH")      or "/RDE"
PGO_EXPLORE_PATHS = {
    "inout":    "(GraphQL reportInOut)",
    # No es una página: es el sondeo de por dónde salen las exploraciones del
    # viajero (la del día y el histórico). Ver pgo_probe_exploraciones.
    "exploraciones": "(GraphQL + Reporte Geos · sondeo)",
    # Tampoco es una página: ¿trae PGO el número de confirmación (CRS) POR
    # VIAJERO? Lo necesita el importador de pasaportes. Ver pgo_probe_crs.
    "crs":      "(GraphQL travellersInhouse · sondeo CRS)",
    # Tampoco: ¿vienen los CRS de las llegadas de hoy y mañana? Lo necesita el
    # rotulador de pasaportes. Ver pgo_probe_llegadas.
    "llegadas": "(GraphQL travellersInhouse hoy/mañana + reportInOut · sondeo)",
    "arrival":  PGO_ARRIVAL_PATH,
    "birthday": PGO_BIRTHDAY_PATH,
    "comedor":  PGO_COMEDOR_PATH,
}
# Ventana del reporte de llegadas. Hacia atrás lo suficiente para alcanzar a
# todos los que siguen en casa (estadía típica de 3-4 noches, con margen);
# hacia adelante para ver quién llega hoy más tarde y mañana.
PGO_ARRIVAL_BACK = int(os.environ.get("PGO_ARRIVAL_BACK") or 10)
PGO_ARRIVAL_FWD  = int(os.environ.get("PGO_ARRIVAL_FWD")  or 1)
# Atacama = 2 (code EATA). Torres del Paine es el 1: pedirle al hotel equivocado
# devuelve datos válidos DE OTRO LODGE y no se nota mirando el resultado.
PGO_HOTEL_ID = int(os.environ.get("PGO_HOTEL_ID") or 2)
PGO_GQL_URL  = os.environ.get("PGO_GQL_URL") or "https://backend.pgo-explora.com"
PGO_DATE_FMT    = os.environ.get("PGO_DATE_FMT")    or "%d-%m-%Y"   # como se ve en el input: 31-07-2026
# Selector del input de fecha y del botón refrescar (texto visible, robusto a
# cambios de clases). Sobrescribibles por env si el markup cambia.
PGO_SEL_DATE    = os.environ.get("PGO_SEL_DATE",    "input[value*='-20'], input[placeholder*='-'], .ant-picker-input input, input[type='text']")
PGO_SEL_REFRESH = os.environ.get("PGO_SEL_REFRESH") or "REFRESCAR"   # se busca por texto (case-insensitive)
PGO_TABLE_SEL   = os.environ.get("PGO_TABLE_SEL",   "")   # vacío = autodetecta la tabla con más filas
# PGO abre siempre en Torres del Paine: hay que cambiar el destino antes de
# pedir cualquier reporte, o la grilla llega sin filas (dibuja el encabezado
# igual, que es lo que despistaba). El destino se elige en la barra superior.
PGO_DESTINO     = os.environ.get("PGO_DESTINO")     or "Atacama"
# TODO(pgo): login — falta ver la pantalla de acceso. Si PGO ya deja sesión por
# cookie, el script igual funciona: si al abrir el reporte NO estamos logueados,
# intenta el formulario con estos selectores. Confirmar con --dump-html.
PGO_LOGIN_PATH  = os.environ.get("PGO_LOGIN_PATH")  or "/login"
PGO_SEL_USER    = os.environ.get("PGO_SEL_USER",    "input[name='usuario'], input[name='username'], input[type='email']")
PGO_SEL_PASS    = os.environ.get("PGO_SEL_PASS",    "input[name='clave'], input[name='password'], input[type='password']")
PGO_SEL_SUBMIT  = os.environ.get("PGO_SEL_SUBMIT",  "button[type='submit'], input[type='submit']")


def norm_key(s):
    """Texto sin tildes en minúscula — para cruzar Dietas ↔ Geos por nombre."""
    return unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().lower().strip()


def _pgo_require():
    """Sólo el usuario y la clave son obligatorios: la URL base tiene default.
    Ojo: en Actions un secret inexistente llega como env var VACÍA, por eso
    todas las constantes de arriba usan `or default` y acá se valida el valor
    ya resuelto (PGO_BASE_URL), no el env crudo."""
    faltan = [k for k in ("PGO_USER", "PGO_PASS") if not os.environ.get(k)]
    if not PGO_BASE_URL:
        faltan.insert(0, "PGO_BASE_URL")
    if faltan:
        raise SystemExit(
            "[sync-viajeros] Fase 2 PGO no configurada: faltan " + ", ".join(faltan)
            + ".\n  Definí esos secrets/variables (nunca en el código) y reintentá."
        )


# JS que extrae una tabla HTML → {headers:[...], rows:[[celda,...],...]}.
# Autodetecta la tabla con más filas si no se pasó un selector explícito.
_PGO_TABLE_JS = r"""
(sel) => {
  const norm = s => (s || '').replace(/\s+/g, ' ').trim();
  const fold = s => norm(s).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const WANT = ['hab','nombre','viajero','nac','edad','grupo','observacion','in/out'];
  const DOW  = ['sun','mon','tue','wed','thu','fri','sat',
                'dom','lun','mar','mie','jue','vie','sab'];

  const rowsOf = (el, cellSel) =>
    [...el.querySelectorAll('tr,[role=row]')].map(r =>
      [...r.querySelectorAll(cellSel)].map(c => norm(c.innerText)));

  // Encabezados y filas de un contenedor (tabla clásica o grilla ARIA)
  const parse = el => {
    const isTable = el.tagName === 'TABLE';
    const hdrSel  = isTable ? 'th' : '[role=columnheader]';
    const cellSel = isTable ? 'td,th' : '[role=gridcell],[role=cell],[role=columnheader]';
    const trs = [...el.querySelectorAll('tr,[role=row]')];
    if (!trs.length) return null;
    let hi = trs.findIndex(r => r.querySelector(hdrSel));
    if (hi < 0) hi = -1;                        // sin encabezado: sólo cuerpo
    const headers = hi >= 0
      ? [...trs[hi].querySelectorAll(hdrSel + ',td')].map(c => norm(c.innerText))
      : [];
    const rows = [];
    for (let i = hi + 1; i < trs.length; i++) {
      const cells = [...trs[i].querySelectorAll(cellSel)].map(c => norm(c.innerText));
      if (cells.some(x => x)) rows.push(cells);
    }
    return {headers, rows, el};
  };

  const score = d => {
    if (!d || !d.headers.length) return -1;
    const h = d.headers.map(fold);
    if (h.every(x => DOW.includes(x))) return -1;          // calendario
    return WANT.filter(w => h.some(x => x.includes(w))).length;
  };

  // Los calendarios de Element UI nunca son candidatos (ni como encabezado ni
  // como cuerpo): se descartan por clase antes de puntuar.
  const esCalendario = el =>
    /date-table|year-table|month-table|picker|calendar/i.test(el.className || '') ||
    !!el.closest('.el-date-picker,.el-picker-panel,[class*=picker],[class*=calendar]');
  const cands = [...document.querySelectorAll('table,[role=table],[role=grid]')]
                  .filter(el => !esCalendario(el))
                  .map(parse).filter(Boolean);
  if (sel) {
    const el = document.querySelector(sel);
    const d = el && parse(el);
    if (d) return {headers: d.headers, rows: d.rows};
  }

  let best = null, bestScore = 0;
  for (const d of cands) {
    const sc = score(d);
    if (sc > bestScore) { bestScore = sc; best = d; }
  }
  if (!best) return null;

  // Element UI (y otros) parten la tabla en DOS: una sólo con los títulos
  // (header fijo) y otra sólo con los datos. Si la mejor candidata no trae
  // filas, se le pega el cuerpo de la tabla hermana cuyo Nº de columnas coincida.
  if (!best.rows.length) {
    const nCols = best.headers.length;
    let body = null;
    const wrap = best.el.closest('div');
    const pool = cands.filter(d => d !== best && d.rows.length);
    const near = pool.filter(d => wrap && wrap.contains(d.el));
    for (const d of (near.length ? near : pool)) {
      const cols = d.rows[0].length;
      if (cols === nCols) { body = d; break; }
      if (!body && Math.abs(cols - nCols) <= 2) body = d;
    }
    if (body) return {headers: best.headers, rows: body.rows};
  }
  return {headers: best.headers, rows: best.rows};
}
"""


def _pgo_dump(page, name):
    """Guarda el HTML de la página para ajustar selectores.
    OJO: el HTML contiene DATOS PERSONALES de huéspedes (nombres, alergias).
    Los artifacts del workflow se suben con retención corta; no publicar."""
    import pathlib
    d = pathlib.Path("pgo-dump"); d.mkdir(exist_ok=True)
    (d / f"{name}.html").write_text(page.content(), encoding="utf-8")
    print(f"[sync-viajeros] HTML guardado en pgo-dump/{name}.html")


def _pgo_fecha_visible(page):
    """Fecha que PGO está mostrando (DD-MM-YYYY) → ISO, o None."""
    try:
        v = page.evaluate(
            "() => { const rx = /^\\s*\\d{1,2}[-\\/]\\d{1,2}[-\\/]\\d{2,4}\\s*$/;"
            "  const i = [...document.querySelectorAll('input')]"
            "    .find(x => x.offsetParent !== null && rx.test(x.value||''));"
            "  return i ? i.value.trim() : null; }")
        if not v:
            return None
        d, m, a = re.split(r"[-/]", v)
        return f"{int(a):04d}-{int(m):02d}-{int(d):02d}"
    except Exception:
        return None


def _pgo_refrescar(page):
    """Aprieta REFRESCAR sin tocar la fecha (PGO ya muestra el día operativo)."""
    try:
        btn = page.get_by_text(re.compile(PGO_SEL_REFRESH, re.I)).first
        if btn.count() > 0:
            btn.click(timeout=8000)
            print("[sync-viajeros] REFRESCAR clickeado (fecha por defecto de PGO).")
        page.wait_for_load_state("networkidle", timeout=60000)
    except Exception as e:
        print(f"[sync-viajeros] Aviso: no pude refrescar ({e}).")


def _pgo_fecha_ok(page, esperada):
    """¿La página quedó en la fecha pedida? Compara contra lo que MUESTRA.

    PGO abre por defecto en el día SIGUIENTE. Si fijar la fecha falla y nadie
    verifica, el reporte se lee igual y trae el día equivocado — un error que
    no se nota porque la app sólo muestra la fecha como etiqueta.
    """
    if not esperada:
        return True
    try:
        visible = _pgo_fecha_visible(page)
    except Exception:
        visible = None
    if not visible:
        print("[sync-viajeros] Aviso: no pude leer la fecha en pantalla para verificarla.")
        return False
    # _pgo_fecha_visible devuelve ISO; `esperada` viene en el formato del input.
    try:
        esp_iso = datetime.datetime.strptime(esperada, PGO_DATE_FMT).date().isoformat()
    except ValueError:
        esp_iso = esperada
    if visible == esp_iso:
        return True
    print(f"[sync-viajeros] ⚠ La página quedó en {visible} y se pidió {esp_iso}.")
    return False


def _pgo_set_date(page, fecha):
    """Fija la fecha del reporte y refresca.

    El campo se ubica POR CONTENIDO: el input visible cuyo valor ya tiene forma
    de fecha (DD-MM-YYYY). Antes se buscaba por CSS y el comodín acababa
    agarrando el BUSCADOR de la página — se tipeaba la fecha ahí, la grilla
    filtraba por ese texto y quedaba vacía. Element UI, además, no usa las
    clases de Ant Design que se habían supuesto.
    """
    try:
        info = page.evaluate("""
          () => {
            const vis = el => el && el.offsetParent !== null;
            const rx = /^\\s*\\d{1,2}[-\\/]\\d{1,2}[-\\/]\\d{2,4}\\s*$/;
            const ins = [...document.querySelectorAll('input')].filter(vis);
            let el = ins.find(i => rx.test(i.value || ''));                 // ya trae una fecha
            if (!el) el = ins.find(i => /fecha|date/i.test(
                          (i.getAttribute('placeholder')||'') + ' ' +
                          (i.className||'') + ' ' + (i.id||'')));
            if (!el) return null;
            el.setAttribute('data-pgo-date', '1');
            return {valor: el.value || '', cls: (el.className||'').slice(0,50),
                    ph: el.getAttribute('placeholder')||''};
          }
        """)
        if not info:
            print("[sync-viajeros] Aviso: no identifiqué el campo de fecha; leo lo que muestre el reporte.")
            return False
        print(f"[sync-viajeros] Campo de fecha detectado (valor actual '{info['valor']}', "
              f"clase '{info['cls']}').")
        if (info["valor"] or "").strip() != fecha:
            loc = page.locator("input[data-pgo-date='1']").first
            loc.click()
            loc.press("Control+a")
            loc.press("Delete")
            loc.type(fecha, delay=45)
            page.keyboard.press("Enter")
            page.wait_for_timeout(400)
        page.keyboard.press("Escape")   # cierra el calendario: si queda abierto tapa la tabla
        page.wait_for_timeout(200)
        # El botón primero como ROLE y recién después por texto: get_by_text
        # suele agarrar un <span> interior que no recibe el click y se va a
        # timeout (pasaba en /comedor). force=True salta el overlay del
        # calendario si quedó abierto por encima.
        clickeado = False
        for intento in (
            lambda: page.get_by_role("button", name=re.compile(PGO_SEL_REFRESH, re.I)).first,
            lambda: page.get_by_text(re.compile(PGO_SEL_REFRESH, re.I)).first,
        ):
            try:
                b = intento()
                if b.count() > 0:
                    b.click(timeout=6000)
                    clickeado = True
                    break
            except Exception:
                continue
        if not clickeado:
            try:
                page.get_by_text(re.compile(PGO_SEL_REFRESH, re.I)).first.click(timeout=4000, force=True)
                clickeado = True
            except Exception:
                pass
        print(f"[sync-viajeros] {'REFRESCAR clickeado.' if clickeado else 'Aviso: no pude clickear REFRESCAR.'}")
        page.wait_for_load_state("networkidle", timeout=60000)
        # POST-CONDICIÓN: que la página quedó de verdad en la fecha pedida. Sin
        # esto el reporte cae a la fecha por defecto de PGO (que es MAÑANA) y
        # los datos salen del día equivocado sin que nada lo denuncie.
        return _pgo_fecha_ok(page, fecha)
    except Exception as e:
        print(f"[sync-viajeros] Aviso: no pude fijar la fecha ({e}); leo lo que muestre el reporte.")
        return False


def _pgo_set_destino(page, destino):
    """Cambia el destino activo (PGO arranca en Torres del Paine).

    En la barra superior está el destino actual; al tocarlo se despliega la
    lista de todos (Torres del Paine, Atacama, Rapanui, …). Sin este cambio los
    reportes salen vacíos: la grilla dibuja su encabezado pero no trae filas,
    porque se consulta otro destino.
    """
    DESTINOS = ["Torres del Paine", "Atacama", "Rapanui", "Valle Sagrado",
                "Santiago", "El Chaltén", "Parque Nacional Patagonia", "Uyuni",
                "Explora Expediciones"]
    # El menú vive en el DOM desde el arranque (Bootstrap: .dropdown-menu con un
    # <a> por destino) pero está oculto hasta tocar el disparador. Por eso se
    # busca el menú primero y desde ahí se deduce el disparador, en vez de
    # adivinar el texto de la cabecera (que trae la inicial del avatar pegada).
    _JS = """
          ([dests, destino]) => {
            // OJO: el menú está oculto hasta que se lo abre, y para un elemento
            // sin layout innerText devuelve ''. Todo el matcheo va por
            // textContent, que sí trae el texto de lo oculto.
            const norm = s => (s||'').replace(/\\s+/g,' ').trim();
            const tiene = t => dests.some(d => norm(t).toLowerCase().includes(d.toLowerCase()));
            let menu = null, hits = 0;
            for (const m of document.querySelectorAll('[class*=dropdown-menu],ul,div')) {
              const items = [...m.children].filter(c => norm(c.textContent));
              if (items.length < 4) continue;
              const n = items.filter(c => tiene(c.textContent)).length;
              if (n > hits) { hits = n; menu = m; }
            }
            if (!menu || hits < 4) return {ok: false};
            // Opción buscada dentro del menú.
            const opt = [...menu.children].concat([...menu.querySelectorAll('*')])
              .find(c => norm(c.textContent).toLowerCase() === destino.toLowerCase());
            if (opt) opt.setAttribute('data-pgo-dest-opt', '1');
            // Disparador: el hermano/ancestro clickeable que abre este menú.
            let trg = menu.previousElementSibling;
            if (!trg && menu.parentElement) {
              trg = menu.parentElement.querySelector(
                '.dropdown-toggle,[data-toggle=dropdown],[aria-haspopup]');
            }
            if (trg) trg.setAttribute('data-pgo-dest-trg', '1');
            return {ok: true, hits, menuCls: (menu.className||'').slice(0,60),
                    opt: !!opt, trg: trg ? norm(trg.textContent).slice(0,40) : null,
                    items: [...menu.children].map(c => norm(c.textContent).slice(0,30))};
          }
        """
    try:
        info = {}
        for _ in range(20):        # la SPA monta la cabecera unos segundos tarde
            info = page.evaluate(_JS, [DESTINOS, destino])
            if info.get("ok"):
                break
            page.wait_for_timeout(1000)
        if not info.get("ok"):
            # None ≠ False: sin menú es lo normal en una cuenta con UN solo
            # hotel (PGO lo esconde). Quién es ese hotel lo confirma después
            # _pgo_verificar_hotel; acá sólo se distingue del fallo.
            print("[sync-viajeros] Sin menú de destinos (cuenta de un solo hotel, "
                  "o la cabecera cambió).")
            return None
        print(f"[sync-viajeros] Menú de destinos: {info['hits']} opciones "
              f"(clase '{info['menuCls']}', disparador '{info.get('trg')}').")
        if not info.get("opt"):
            print(f"[sync-viajeros] Aviso: el menú no trae '{destino}'. "
                  f"Opciones vistas: {info.get('items')}")
            return False
        # Abrir el menú (si el disparador existe) y elegir. El click va por JS
        # porque Playwright rechaza clickear lo que aún está oculto.
        if info.get("trg"):
            page.eval_on_selector("[data-pgo-dest-trg='1']", "el => el.click()")
            page.wait_for_timeout(600)
        try:
            page.locator("[data-pgo-dest-opt='1']").first.click(timeout=4000)
        except Exception:
            page.eval_on_selector("[data-pgo-dest-opt='1']", "el => el.click()")
        page.wait_for_load_state("networkidle", timeout=60000)
        page.wait_for_timeout(1500)
        print(f"[sync-viajeros] Destino cambiado a {destino}.")
        return True
    except Exception as e:
        print(f"[sync-viajeros] Aviso: no pude cambiar el destino ({e}).")
        return False


def _pgo_verificar_hotel(page, date_str):
    """Corta el sync si la cuenta de PGO no puede leer Atacama (PGO_HOTEL_ID).

    Pasó el 2026-12-10: a la cuenta del sync le quitaron Atacama, la API
    contestó PERMISSION_DENIED, el roster cayó al respaldo HTML y las páginas
    mostraron el único hotel que le quedaba — Torres del Paine — que se
    escribió en Firebase como si fuera Atacama. Datos válidos de OTRO lodge:
    nada en la app lo delata. Mejor el último dato bueno (viejo, con su hora a
    la vista) que un dato fresco de otro hotel.

    Devuelve True si la API confirmó el acceso; False si no se pudo confirmar
    (error no de permisos: red, sesión). Un permiso negado es SystemExit.
    """
    q = """query ($hotelId: ID!, $date: Date!) {
             reportInOut(hotelId: $hotelId, date: $date) { cantTravellerTodayNight } }"""
    try:
        res = pgo_graphql(page, q, {"hotelId": str(PGO_HOTEL_ID), "date": date_str})
    except Exception as e:
        print(f"[sync-viajeros] Aviso: no pude confirmar el hotel ({type(e).__name__}: {e}).")
        return False
    errs = res.get("errors") or []
    negado = [e for e in errs if isinstance(e, dict) and (
        (e.get("extensions") or {}).get("code") == "PERMISSION_DENIED"
        or e.get("code") == "PERMISSION_DENIED"
        or "acceso" in str(e.get("message", "")).lower())]
    if negado:
        raise SystemExit(
            f"[sync-viajeros] ⚠ PGO niega el acceso al hotel {PGO_HOTEL_ID} ({PGO_DESTINO}): "
            f"“{negado[0].get('message')}”.\n"
            "  No escribo nada: las páginas de PGO mostrarían otro lodge y se guardaría como\n"
            "  si fuera este. Revisá qué hoteles tiene la cuenta del secret PGO_USER.")
    if errs or "data" not in res:
        print(f"[sync-viajeros] Aviso: no pude confirmar el hotel ({str(errs or res)[:200]}).")
        return False
    print(f"[sync-viajeros] Hotel {PGO_HOTEL_ID} ({PGO_DESTINO}): acceso confirmado.")
    return True


def _pgo_verificar_mismo_hotel(roster_api, geos):
    """Corta si el Reporte Geos (HTML) es de otro hotel que el roster (API).

    La API pide el hotel por id; las páginas muestran el destino activo de la
    sesión. Si el cambio de destino falla en una cuenta con varios hoteles,
    comedor, RDE y cumpleaños saldrían de otro lodge aunque el roster esté
    bien. Si el Geos y el roster no comparten casi a nadie, no son el mismo
    hotel.
    """
    if not roster_api or not geos:
        return
    api = {norm_key(fix_mojibake(r[1])) for r in roster_api if r[1]}
    html = set()
    for raw in geos:
        n = (_remap(raw, PGO_GEOS_COLS).get("nombre") or "").strip()
        if n:
            html.add(norm_key(fix_mojibake(n)))
    if not api or not html:
        return
    comun = len(api & html) / min(len(api), len(html))
    print(f"[sync-viajeros] Geos ↔ roster: {len(api & html)} nombres en común "
          f"({comun:.0%} de {min(len(api), len(html))}).")
    if comun < 0.5:
        raise SystemExit(
            f"[sync-viajeros] ⚠ El Reporte Geos (HTML) y el roster de la API no comparten "
            f"viajeros ({comun:.0%}): las páginas de PGO están mostrando OTRO hotel.\n"
            "  No escribo nada. Revisá el cambio de destino (PGO_DESTINO) y la cuenta.")


def _pgo_structure_report(page):
    """Mapa de la estructura de la página cuando no aparece la grilla esperada.

    Sólo títulos de columna y nombres de clase — nunca datos de huéspedes.
    """
    try:
        info = page.evaluate("""
          () => {
            const norm = s => (s||'').replace(/\\s+/g,' ').trim();
            const out = {tables: [], aria: [], repes: []};
            for (const t of document.querySelectorAll('table')) {
              const tr = t.querySelector('tr');
              out.tables.push({filas: t.querySelectorAll('tr').length,
                               cls: (t.className||'').slice(0,60),
                               head: tr ? norm(tr.innerText).slice(0,120) : ''});
            }
            for (const g of document.querySelectorAll('[role=table],[role=grid]')) {
              out.aria.push({rol: g.getAttribute('role'),
                             filas: g.querySelectorAll('[role=row]').length,
                             cls: (g.className||'').slice(0,60)});
            }
            for (const el of document.querySelectorAll('div,ul,tbody')) {
              const n = el.children.length;
              if (n < 8) continue;
              const tags = new Set([...el.children].map(c => c.tagName));
              if (tags.size !== 1) continue;
              const c0 = el.children[0];
              out.repes.push({hijos: n, tag: [...tags][0],
                              cls: (el.className||'').slice(0,60),
                              muestra: norm(c0.innerText || c0.textContent).slice(0,90)});
            }
            out.repes = out.repes.sort((a,b)=>b.hijos-a.hijos).slice(0,5);
            return out;
          }
        """)
    except Exception as e:
        print(f"[sync-viajeros] (no pude mapear la estructura: {e})")
        return
    print("[sync-viajeros] --- estructura de la página ---")
    for t in info.get("tables", []):
        print(f"[sync-viajeros]   <table> filas={t['filas']} clase='{t['cls']}' encabezado='{t['head']}'")
    for g in info.get("aria", []):
        print(f"[sync-viajeros]   grilla ARIA role={g['rol']} filas={g['filas']} clase='{g['cls']}'")
    for r in info.get("repes", []):
        print(f"[sync-viajeros]   contenedor repetido <{r['tag']}> hijos={r['hijos']} "
              f"clase='{r['cls']}' 1er_hijo='{r['muestra']}'")


def _pgo_extraer_tabla(page, dup=False):
    """La grilla que se esté mostrando → [{encabezado_normalizado: valor}].

    Es la segunda mitad de _pgo_read_report, separada para poder releer la
    tabla después de forzar un refresco sin volver a navegar ni re-fijar la
    fecha (si se navega, PGO vuelve a su fecha por defecto).
    """
    data = None
    for _ in range(30):                           # hasta ~30 s
        data = page.evaluate(_PGO_TABLE_JS, PGO_TABLE_SEL or None)
        if data and data.get("rows"):
            break
        page.wait_for_timeout(1000)
    if not data or not data.get("rows"):
        return []
    headers = _pgo_headers(data["headers"], dup)
    return [{headers[i]: fix_mojibake(cells[i])
             for i in range(min(len(headers), len(cells)))}
            for cells in data["rows"]]


def _pgo_headers(crudos, dup=False):
    """Encabezados normalizados; con `dup`, los repetidos van numerados."""
    headers = [norm_key(h) for h in crudos]
    if dup:
        vistos = {}
        for i, h in enumerate(headers):
            vistos[h] = vistos.get(h, 0) + 1
            if vistos[h] > 1:
                headers[i] = f"{h} {vistos[h]}"
    return headers


def _pgo_read_report(page, path, fecha, dump_name=None, kind=None, date_iso=None,
                     dup=False):
    """Abre un reporte, fija la fecha y devuelve [{encabezado_normalizado: valor}].

    `kind` (arrival/birthday) selecciona un preparador de filtros propio: esos
    reportes NO usan el input DD-MM-YYYY + REFRESCAR de los demás. Sin `kind`
    el comportamiento es exactamente el de siempre.

    `dup=True` numera los encabezados repetidos ('exploracion', 'exploracion 2').
    El RDE trae dos columnas "Exploración" (AM y PM) y en el dict la segunda
    pisaba a la primera. Es opcional para no cambiar qué valor queda en los
    reportes que ya se leen.
    """
    url = PGO_BASE_URL + path
    page.goto(url, wait_until="networkidle", timeout=60000)
    fecha_ok = True
    if kind in ("arrival", "birthday"):
        _pgo_prepare_report(page, kind, date_iso)
    elif fecha:
        fecha_ok = _pgo_set_date(page, fecha)
    else:
        _pgo_refrescar(page)
    if dump_name:
        _pgo_dump(page, dump_name)
    data = None
    for intento in range(30):                     # hasta ~30 s
        data = page.evaluate(_PGO_TABLE_JS, PGO_TABLE_SEL or None)
        if data and data.get("rows"):
            break
        page.wait_for_timeout(1000)
    if not data or not data.get("rows"):
        _pgo_structure_report(page)
        raise SystemExit(
            f"[sync-viajeros] No encontré la grilla de datos en {url}.\n"
            "  Arriba va un mapa de la estructura de la página para ajustar el"
            " extractor (o fijá PGO_TABLE_SEL con el selector correcto)."
        )
    headers = _pgo_headers(data["headers"], dup)
    out = []
    for cells in data["rows"]:
        # fix_mojibake acá y no más abajo: es el ÚNICO punto por el que pasan
        # todas las tablas de PGO, así ningún reporte nuevo hereda el problema.
        # Además el cruce Geos↔Dietas es por nombre normalizado: si un lado
        # viniera con "PÃ©rez" y el otro con "Pérez", el viajero no cruzaría.
        out.append({headers[i]: fix_mojibake(cells[i])
                    for i in range(min(len(headers), len(cells)))})
    print(f"[sync-viajeros] {path}: {len(out)} filas · columnas: {', '.join(headers)}"
          + ("" if fecha_ok else "  ⚠ FECHA NO VERIFICADA"))
    _pgo_read_report.ultima_fecha_ok = fecha_ok
    return out


def _pgo_form_report(page, titulo):
    """Imprime la estructura del formulario de acceso en el log.

    Sólo metadatos del formulario (type/name/id/placeholder/estado) — nunca
    valores tipeados ni datos de huéspedes. Es lo que permite ajustar el login
    sin tener que bajarse el HTML.
    """
    try:
        info = page.evaluate("""
          () => {
            const vis = el => el && el.offsetParent !== null;
            const inputs = [...document.querySelectorAll('input,select,textarea')]
              .filter(vis).map(i => ({
                tag: i.tagName.toLowerCase(),
                type: (i.getAttribute('type')||'').toLowerCase(),
                name: i.getAttribute('name')||'', id: i.id||'',
                ph: i.getAttribute('placeholder')||'',
                maxlength: i.getAttribute('maxlength')||'',
                filled: !!(i.value && i.value.length)
              }));
            const btns = [...document.querySelectorAll('button,input[type=submit]')]
              .filter(vis).map(b => ({
                text: (b.innerText||b.value||'').trim().slice(0,40),
                type: (b.getAttribute('type')||'').toLowerCase(),
                disabled: !!b.disabled
              }));
            const f = document.querySelector('form');
            return {inputs, btns, action: f ? (f.getAttribute('action')||'') : '(sin <form>)'};
          }
        """)
    except Exception as e:
        print(f"[sync-viajeros] (no pude inspeccionar el formulario: {e})")
        return
    print(f"[sync-viajeros] --- {titulo} ---")
    print(f"[sync-viajeros]   form action: {info.get('action')}")
    for i in info.get("inputs", []):
        print("[sync-viajeros]   campo: tag={tag} type={type} name={name} id={id} "
              "placeholder={ph} maxlength={maxlength} con_valor={filled}".format(**i))
    for b in info.get("btns", []):
        print("[sync-viajeros]   boton: texto='{text}' type={type} deshabilitado={disabled}".format(**b))


def _pgo_type(page, selector, value):
    """Escribe en un campo como lo haría una persona.

    Los campos de RUT suelen llevar máscara (se formatean mientras se tipea) y
    esos componentes ignoran un `fill()` que asigna el valor de una sola vez.
    Por eso: click, limpiar y tipear tecla por tecla. Si aun así el campo queda
    vacío, se cae al setter nativo + eventos para que el framework se entere.
    """
    loc = page.locator(selector).first
    loc.click()
    try:
        loc.press("Control+a")
        loc.press("Delete")
    except Exception:
        pass
    loc.type(value, delay=45)
    try:
        if (loc.input_value() or "").strip():
            return
    except Exception:
        return
    print("[sync-viajeros] El campo quedó vacío al tipear; uso setter nativo.")
    loc.evaluate(
        "(el, v) => { const p = Object.getPrototypeOf(el);"
        " const d = Object.getOwnPropertyDescriptor(p, 'value');"
        " d && d.set ? d.set.call(el, v) : (el.value = v);"
        " el.dispatchEvent(new Event('input', {bubbles:true}));"
        " el.dispatchEvent(new Event('change', {bubbles:true})); }", value)


def _pgo_error_msg(page):
    """Texto de error visible tras un login fallido (ej. 'RUT inválido').

    Busca primero contenedores típicos de alerta y, si no hay, cualquier texto
    corto visible que mencione una palabra de error. Devuelve '' si no encuentra.
    """
    try:
        return page.evaluate("""
          () => {
            const vis = el => el && el.offsetParent !== null;
            const sels = ['.error','.alert','.ant-message','.ant-form-item-explain',
                          '.invalid-feedback','[role=alert]','.toast','.notification'];
            for (const s of sels) {
              const el = [...document.querySelectorAll(s)].find(vis);
              if (el && el.innerText.trim()) return el.innerText.trim().slice(0, 200);
            }
            const rx = /(incorrect|invalid|inv\\u00e1lid|err|no existe|no coincide|requerid|oblig)/i;
            const el = [...document.querySelectorAll('span,div,p,small,label')]
              .filter(vis)
              .find(e => e.children.length === 0 && rx.test(e.innerText||'')
                         && (e.innerText||'').trim().length < 160);
            return el ? el.innerText.trim() : '';
          }
        """) or ""
    except Exception:
        return ""


def _pgo_login(page):
    """Completa el formulario de acceso.

    No adivina el `name` del campo de usuario: ubica el input de CONTRASEÑA y
    toma el input de texto/email inmediatamente anterior dentro del mismo form.
    Es la estructura de cualquier login y sobrevive a cambios de nomenclatura.
    Si eso falla, cae a los selectores configurables PGO_SEL_USER.
    """
    user, pwd = os.environ["PGO_USER"], os.environ["PGO_PASS"]
    filled = page.evaluate("""
      () => {
        const pass = [...document.querySelectorAll("input[type='password']")]
                      .find(i => i.offsetParent !== null);
        if (!pass) return null;
        const scope = pass.closest('form') || document;
        const cands = [...scope.querySelectorAll("input")].filter(i =>
          i !== pass && i.offsetParent !== null &&
          ['text','email','tel',''].includes((i.getAttribute('type')||'').toLowerCase()));
        const idx = cands.findIndex(i => pass.compareDocumentPosition(i) & Node.DOCUMENT_POSITION_PRECEDING);
        const u = idx >= 0 ? cands[cands.length - 1] : (cands[0] || null);
        if (!u) return null;
        return {name: u.getAttribute('name') || '', id: u.id || '',
                ph: u.getAttribute('placeholder') || ''};
      }
    """)
    if filled:
        desc = filled.get("name") or filled.get("id") or filled.get("ph") or "(sin nombre)"
        print(f"[sync-viajeros] Campo de usuario detectado: {desc}")
        sel = (f"input#{filled['id']}" if filled.get("id")
               else (f"input[name='{filled['name']}']" if filled.get("name")
                     else "input:not([type='password'])"))
    else:
        sel = PGO_SEL_USER
    _pgo_type(page, sel, user)
    _pgo_type(page, PGO_SEL_PASS, pwd)
    # Enviar: botón de submit si existe, si no Enter en la contraseña.
    btn = page.locator(PGO_SEL_SUBMIT)
    if btn.count() > 0:
        btn.first.click()
    else:
        page.keyboard.press("Enter")


def _pgo_logged_in(page):
    """Heurística: si hay un campo de contraseña VISIBLE, no hay sesión.

    Ojo con las SPA: al loguearse suelen ocultar el formulario sin sacarlo del
    DOM, así que contar los inputs no alcanza — hay que mirar visibilidad
    (offsetParent nulo = oculto por display:none en él o en algún ancestro).
    """
    try:
        return not page.evaluate(
            "() => [...document.querySelectorAll(\"input[type='password']\")]"
            "        .some(i => i.offsetParent !== null)"
        )
    except Exception:
        return True


# ── Descubrimiento de reportes nuevos (--explore) ────────────────────────────
# Calibrar un extractor a ciegas cuesta una corrida de CI por suposición (§4.1
# de ARCHITECTURE). Esto imprime lo justo para acertar a la primera: qué
# columnas trae cada reporte y con QUÉ FORMATO vienen los valores.
#
# Privacidad: las letras se enmascaran con 'x' y sólo sobreviven dígitos y
# puntuación — que es exactamente lo que hace falta para leer un formato.
# "Chenjie Yuan" → "xxxxxxx xxxx"; "14:30" y "31-08-2026" quedan intactos.
_MOJIBAKE = re.compile(r"[ÃÂ][\x80-\xbf©®¡¿]|Ã©|Ã±|Ãº|Ã¡|Ã³")


# Tokens que NO son datos personales y sí son necesarios para entender la
# columna: sin esto "IN 09:45" salía como "xx 09:45" y no se sabía si la hora
# era de entrada o de salida.
_SAFE_TOKENS = {"IN", "OUT", "AM", "PM", "DT", "DR", "NO", "SI", "N/A", "-", "OK",
                "CI", "CO", "IN/OUT", "ADT", "CHD", "PAX", "VIP"}


def _mask_value(v):
    """Enmascara letras, conserva dígitos, símbolos y tokens estructurales."""
    def _tok(m):
        w = m.group(0)
        return w if w.upper() in _SAFE_TOKENS else re.sub(r"[^\W\d_]", "x", w, flags=re.UNICODE)
    return re.sub(r"[^\W\d_]+", _tok, str(v or ""), flags=re.UNICODE)


def _pgo_profile(nombre, rows, muestras=3):
    """Imprime columnas + formato enmascarado + señales de mojibake."""
    if not rows:
        print(f"[explore] {nombre}: 0 filas")
        return
    cols = list(rows[0].keys())
    print(f"[explore] ── {nombre}: {len(rows)} filas · {len(cols)} columnas ──")
    for c in cols:
        vals = [r.get(c, "") for r in rows if str(r.get(c, "")).strip()]
        ejemplos = " | ".join(_mask_value(v)[:26] for v in vals[:muestras]) or "(vacía)"
        # Señales útiles para el mapeo: ¿hay horas? ¿fechas? ¿mojibake?
        marcas = []
        if any(re.search(r"\d{1,2}:\d{2}", str(v)) for v in vals):  marcas.append("HORA")
        if any(re.search(r"\d{1,2}[-/]\d{1,2}", str(v)) for v in vals): marcas.append("FECHA")
        n_moji = sum(1 for v in vals if _MOJIBAKE.search(str(v)))
        if n_moji: marcas.append(f"MOJIBAKE×{n_moji}")
        tag = ("  ← " + " ".join(marcas)) if marcas else ""
        print(f"[explore]   {c!r:34} llenas={len(vals):>3}  {ejemplos}{tag}")


def _pgo_click_text(page, *textos):
    """Click en el primer botón visible cuyo texto coincida (case-insensitive)."""
    for txt in textos:
        try:
            btn = page.get_by_role("button", name=re.compile(txt, re.I)).first
            if btn and btn.is_visible():
                btn.click()
                print(f"[sync-viajeros] Botón '{txt}' clickeado.")
                return True
        except Exception:
            pass
    return False


def _pgo_fill_inputs(page, selector, valores):
    """Tipea valores en inputs de Element UI, tecla por tecla.

    fill() setea el valor de una sola vez y los componentes de Element UI lo
    descartan (misma trampa que el RUT del login, §4.1). Además cada campo se
    confirma con Enter, que es lo que cierra el panel del date-picker.
    """
    campos = page.query_selector_all(selector)
    if not campos:
        return 0
    n = 0
    for el, val in zip(campos, valores):
        try:
            el.click()
            page.wait_for_timeout(150)
            try:
                el.fill("")
            except Exception:
                el.press("Control+a")
            el.type(val, delay=45)
            page.wait_for_timeout(120)
            el.press("Enter")
            page.wait_for_timeout(250)
            n += 1
        except Exception as e:
            print(f"[sync-viajeros] (no pude escribir '{val}' en {selector}: {type(e).__name__})")
    return n


def _pgo_close_overlay(page):
    """Cierra el panel flotante del date-picker de Element UI.

    Si queda abierto tapa la grilla y, peor, sobrevive a la navegación: el
    reporte SIGUIENTE hereda el overlay y su propio click de fecha expira.
    """
    for _ in range(3):
        try:
            page.keyboard.press("Escape")
            page.wait_for_timeout(150)
            if not page.query_selector(".el-picker-panel:not([style*='display: none'])"):
                return True
            page.mouse.click(5, 5)          # click fuera de cualquier panel
            page.wait_for_timeout(200)
        except Exception:
            break
    return False


def _pgo_fill_range(page, desde, hasta):
    """Range-picker de Element UI: los dos extremos en UNA sola interacción.

    Clickear cada input por separado reabre el panel y descarta lo tipeado. El
    flujo que funciona es: click en el primero, tipear, Enter (el foco salta al
    segundo), tipear, Enter, y recién ahí cerrar el panel.
    """
    campos = page.query_selector_all(".el-range-input")
    if len(campos) < 2:
        return 0
    try:
        campos[0].click()
        page.wait_for_timeout(250)
        for el, val in ((campos[0], desde), (campos[1], hasta)):
            try:
                el.fill("")
            except Exception:
                el.press("Control+a")
            el.type(val, delay=45)
            page.wait_for_timeout(150)
            el.press("Enter")
            page.wait_for_timeout(350)
    except Exception as e:
        print(f"[sync-viajeros] (range-picker: {type(e).__name__}: {e})")
        return 0
    _pgo_close_overlay(page)
    return 2


def _pgo_prepare_report(page, kind, date_str):
    """Prepara los filtros propios de cada reporte nuevo.

    Ninguno usa el patrón de _pgo_set_date (input DD-MM-YYYY + REFRESCAR):
      · arrival  → date-picker de RANGO (.el-range-input), formato DD-MM-YYYY
      · birthday → dos inputs de MES (.el-input__inner), formato MM-YYYY
      · comedor  → el de siempre; lo maneja _pgo_read_report
    """
    d = datetime.date.fromisoformat(date_str) if date_str else datetime.date.today()
    if kind == "arrival":
        # Rango que cubre a los in-house: llegadas de los últimos días y las de
        # hoy. El check-out puede caer bastante más adelante que el rango.
        desde = (d - datetime.timedelta(days=PGO_ARRIVAL_BACK)).strftime("%d-%m-%Y")
        hasta = (d + datetime.timedelta(days=PGO_ARRIVAL_FWD)).strftime("%d-%m-%Y")
        n = _pgo_fill_range(page, desde, hasta)
        print(f"[sync-viajeros] arrival: rango {desde} → {hasta} ({n} campos escritos)")
    elif kind == "birthday":
        mes = d.strftime("%m-%Y")
        n = _pgo_fill_inputs(page, ".el-input__inner", [mes, mes])
        print(f"[sync-viajeros] birthday: mes {mes} ({n} campos escritos)")
    else:
        return
    _pgo_click_text(page, "buscar", "refrescar", "consultar")
    # El panel del picker sobrevive a la navegación y rompe el reporte
    # siguiente: cerrarlo SIEMPRE, aunque este reporte ya haya cargado.
    _pgo_close_overlay(page)
    page.wait_for_timeout(1200)


_SECRET_KEY_RX = re.compile(r"token|auth|password|clave|secret|jwt|apikey|api_key|bearer", re.I)


def _shape(obj, depth=0, max_depth=4):
    """Esqueleto de un JSON: claves y TIPOS, nunca valores.

    Es lo que permite entender la forma de una respuesta de la API sin volcar
    datos de huéspedes al log de CI. De las listas describe sólo el 1er ítem.
    """
    pad = "  " * depth
    if depth >= max_depth:
        return f"{pad}…"
    if isinstance(obj, dict):
        if not obj:
            return f"{pad}{{}}"
        out = []
        for k, v in list(obj.items())[:25]:
            if isinstance(v, (dict, list)):
                out.append(f"{pad}{k}:\n{_shape(v, depth + 1, max_depth)}")
            else:
                out.append(f"{pad}{k}: <{type(v).__name__}>")
        return "\n".join(out)
    if isinstance(obj, list):
        return f"{pad}[{len(obj)} ítems]" + (f"\n{_shape(obj[0], depth + 1, max_depth)}" if obj else "")
    return f"{pad}<{type(obj).__name__}>"


def _redact(s, limit=1200):
    """Enmascara valores de claves sensibles en un cuerpo de request."""
    s = str(s or "")
    s = re.sub(r'("(?:[^"]*(?:token|auth|password|clave|secret|jwt|key)[^"]*)"\s*:\s*")[^"]*',
               r"\1***", s, flags=re.I)
    return s[:limit] + ("…" if len(s) > limit else "")


def pgo_api_probe(page, api_calls):
    """Registra los POST a la API de PGO: query enviada + forma de la respuesta."""
    def _on_resp(resp):
        try:
            req = resp.request
            if req.resource_type not in ("xhr", "fetch"):
                return
            if "backend.pgo-explora.com" not in resp.url:
                return
            entry = {"pagina": page.url.rstrip("/").split("/")[-1] or "?",
                     "url": resp.url, "metodo": req.method, "status": resp.status,
                     "req": _redact(req.post_data), "shape": None}
            try:
                entry["shape"] = _shape(resp.json())
            except Exception:
                entry["shape"] = "(respuesta no-JSON)"
            api_calls.append(entry)
        except Exception:
            pass
    page.on("response", _on_resp)


def pgo_graphql(page, query, variables=None, endpoint="/api/"):
    """Ejecuta GraphQL desde el contexto de la página YA autenticada.

    Hacerlo con page.evaluate (y no con requests) es lo que evita reimplementar
    el login: el fetch sale del propio origen, heredando cookies y headers de
    la sesión que Playwright ya abrió.
    """
    return page.evaluate(
        """async ([url, q, v]) => {
             const r = await fetch(url, {
               method: 'POST',
               headers: {'Content-Type': 'application/json'},
               credentials: 'include',
               body: JSON.stringify({query: q, variables: v || {}})
             });
             try { return await r.json(); } catch(e) { return {error: 'no-json', status: r.status}; }
           }""",
        ["https://backend.pgo-explora.com" + endpoint, query, variables or {}])


# Palabras por las que vale la pena filtrar el esquema: lo que buscamos son las
# queries de llegadas/salidas, comedor y cumpleaños.
_GQL_INTERES = re.compile(
    r"arriv|llegad|checkin|check_in|checkout|check_out|inout|in_out|depart|salid|"
    r"birth|cumple|comedor|dining|meal|food|breakfast|desayun|lunch|almuerz|dinner|cena|"
    r"reserv|traveller|traveler|viajer|room|hab|occupancy|stay", re.I)


def pgo_introspect(page):
    """Lista las queries del esquema GraphQL de PGO (nombres y argumentos).

    Es lo que reemplaza a adivinar: en vez de probar selectores o nombres de
    query a ciegas, el propio backend dice qué existe y qué argumentos toma.
    """
    q = """{ __schema { queryType { name fields {
              name
              args { name type { name kind ofType { name kind } } }
              type { name kind ofType { name kind } }
            } } } }"""
    try:
        data = pgo_graphql(page, q)
    except Exception as e:
        print(f"[explore] introspección: fallo al consultar ({type(e).__name__}: {e})")
        return
    if not isinstance(data, dict) or not data.get("data", {}).get("__schema"):
        print(f"[explore] introspección no disponible. Respuesta: {str(data)[:300]}")
        return
    fields = data["data"]["__schema"]["queryType"]["fields"] or []
    print(f"\n[explore] === Esquema GraphQL: {len(fields)} queries ===")

    def _tname(t):
        if not t:
            return "?"
        return t.get("name") or (t.get("ofType") or {}).get("name") or t.get("kind") or "?"

    relevantes = [f for f in fields if _GQL_INTERES.search(f["name"])]
    print(f"[explore] --- {len(relevantes)} relacionadas con llegadas/comedor/viajeros ---")
    for f in sorted(relevantes, key=lambda x: x["name"]):
        args = ", ".join(f"{a['name']}: {_tname(a.get('type'))}" for a in (f.get("args") or []))
        print(f"[explore]   {f['name']}({args}) -> {_tname(f.get('type'))}")
    print("[explore] --- resto (sólo nombres) ---")
    otros = sorted(f["name"] for f in fields if f not in relevantes)
    for i in range(0, len(otros), 6):
        print("[explore]   " + " · ".join(otros[i:i + 6]))


# Tipos cuya forma hay que conocer para mapear los reportes nuevos. Los
# anidados (TypeTravellerIn, DetailType…) los descubre la recursión sola.
PGO_TYPES_INTERES = [
    "TypeTravellersInOut", "ReportDinningRoomType", "BirthdayReportType",
    "LuchOutType",
]
# ReservationType tiene 135 campos: se filtra a lo que sirve para horas,
# habitación, fechas y pax, o el log se vuelve ilegible.
PGO_TYPES_GRANDES = ["ReservationType", "TravellerType"]
_GQL_CAMPO_INTERES = re.compile(
    r"hour|time|hora|arriv|llegad|checkin|check_in|checkout|check_out|in$|out$|"
    r"date|fecha|room|hab|pax|adult|child|niñ|nino|name|nombre|nationality|nacional|"
    r"age|edad|group|grupo|status|estado|meal|comida|diet|breakfast|lunch|dinner", re.I)


def _gql_tname(t, depth=0):
    """Nombre legible de un tipo GraphQL, desenvolviendo NON_NULL/LIST."""
    if not t or depth > 4:
        return "?"
    n = t.get("name")
    if n:
        return n
    k = t.get("kind") or "?"
    inner = _gql_tname(t.get("ofType"), depth + 1)
    return f"[{inner}]" if k == "LIST" else (f"{inner}!" if k == "NON_NULL" else inner)


_GQL_ESCALARES = {"String", "Int", "Float", "Boolean", "ID", "Date", "DateTime",
                  "Time", "JSONString", "Decimal", "UUID"}


def pgo_introspect_types(page, nombres, max_depth=2, _vistos=None, _depth=0, _filtro=None):
    """Campos de cada tipo, siguiendo los tipos anidados de forma RECURSIVA.

    Sin recursión haría falta una corrida de CI por nivel: TypeTravellersInOut
    apunta a TypeTravellerIn, que es donde viven las horas. Sólo esquema —
    nombres y tipos de campo, jamás valores.

    `_filtro` recorta los tipos gigantes (ReservationType tiene 135 campos) a lo
    que de verdad importa, para que el log siga siendo legible.
    """
    vistos = _vistos if _vistos is not None else set()
    pendientes = []
    for nom in nombres:
        if not nom or nom in vistos or nom in _GQL_ESCALARES:
            continue
        vistos.add(nom)
        q = ('{ __type(name: "%s") { name kind fields { name type '
             '{ name kind ofType { name kind ofType { name kind } } } } } }' % nom)
        try:
            t = (pgo_graphql(page, q).get("data") or {}).get("__type")
        except Exception as e:
            print(f"[explore] tipo {nom}: error {type(e).__name__}")
            continue
        if not t:
            print(f"[explore] tipo {nom}: no existe en el esquema")
            continue
        campos = t.get("fields") or []
        campos_m = [f for f in campos if not _filtro or _filtro.search(f["name"])]
        recorte = f" (mostrando {len(campos_m)} de {len(campos)})" if len(campos_m) != len(campos) else ""
        print(f"\n[explore] === {t['name']} ({t.get('kind')}) · {len(campos)} campos{recorte} ===")
        for f in campos_m:
            tn = _gql_tname(f.get("type"))
            print(f"[explore]   {f['name']:34} {tn}")
            base = tn.strip("[]!")
            if base not in _GQL_ESCALARES and base not in vistos:
                pendientes.append(base)
    if pendientes and _depth < max_depth:
        pgo_introspect_types(page, pendientes, max_depth, vistos, _depth + 1, _filtro)


def pgo_resolve_hotel(page):
    """Lista los hoteles con su id y código.

    El dashboard pide hotelId 1 y arrival-report pide 2: consultar con el id
    equivocado devuelve datos válidos DE OTRO LODGE, y eso no se nota mirando.
    Nombres de hotel — no hay datos personales acá.
    """
    try:
        data = pgo_graphql(page, "{ hotelsList { id code name } defaultHotelSelected }")
        d = data.get("data") or {}
    except Exception as e:
        print(f"[explore] hotelsList: error {type(e).__name__}: {e}")
        return
    print(f"\n[explore] === Hoteles (defaultHotelSelected={d.get('defaultHotelSelected')}) ===")
    for h in (d.get("hotelsList") or []):
        marca = "  ← ATACAMA" if "atacama" in str(h.get("name", "")).lower() else ""
        print(f"[explore]   id={h.get('id'):>3}  code={h.get('code'):<8} {h.get('name')}{marca}")


# ── Horas de movimiento (GraphQL) ────────────────────────────────────────────
# Qué hora manda para decir que alguien "ya no está": la del TRANSPORTE, no la
# del checkout. El checkout es administrativo (mediodía nominal); lo que corta
# de verdad el consumo en el comedor es cuándo se suben a la van. Decisión del
# owner (2026-08-16). Cuando no hay transporte registrado se cae al checkout, y
# si tampoco hay, al borde del día — nunca se inventa una hora intermedia.
_INOUT_FIELDS = """
  room checkin checkout guestCount confirmationNumber
  arrivalTransportDatetime departureTransportDatetime
  arrivalTransportCarrier arrivalTransportId
  departureTransportCarrier departureTransportId
  arrivalStatus departureStatus
"""


def _vuelo(carrier, num):
    """'LA' + '147' -> 'LA 147'. En transporte terrestre PGO repite el mismo
    código en los dos campos (TUYU/TUYU), y ahí se colapsa a uno solo."""
    c, n = str(carrier or "").strip(), str(num or "").strip()
    if c and n and c != n:
        return f"{c} {n}"
    return c or n


def _iso_dt(v):
    """Normaliza los formatos de fecha-hora de PGO a 'YYYY-MM-DDTHH:MM' o ''."""
    s = str(v or "").strip()
    if not s or s.lower() in ("none", "null"):
        return ""
    s = s.replace("/", "-")
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})[T ]?(\d{2}):(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}T{m.group(4)}:{m.group(5)}"
    m = re.search(r"(\d{1,2})-(\d{1,2})-(\d{4})[T ]?(\d{2}):(\d{2})", s)   # DD-MM-YYYY
    if m:
        return f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}T{m.group(4)}:{m.group(5)}"
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)                           # sólo fecha
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return ""


# ── Reporte de comedor ───────────────────────────────────────────────────────
# Agrupa a los in-house por grupo de reserva y dice cuántos cubiertos hay por
# servicio. dt = desayuno TEMPRANO (excursión o vuelo antes de que abra el
# comedor), dr = desayuno REGULAR; los desayunos son dt + dr. Confirmado por el
# owner (2026-08-16).
PGO_COMEDOR_COLS = {
    "grupo": "grupo", "habitaciones": "habs", "habitacion": "habs",
    "n": "n", "pax": "n",
    "am in/out": "mov", "in/out": "mov",
    "dt": "dt", "dr": "dr",
    "almuerzos": "almuerzos", "almuerzo": "almuerzos",
    "cena": "cena", "cenas": "cena",
    "observaciones": "obs", "observacion": "obs",
}


def fix_mojibake(s):
    """Repara UTF-8 servido como latin-1: 'PÃ©rez' → 'Pérez'.

    PGO lo hace en varios reportes. Importa porque estos textos se muestran en
    la app, y porque cualquier cruce por nombre falla si un lado viene torcido.
    Si el round-trip no es reversible se devuelve el original: nunca se empeora.
    """
    t = str(s or "")
    if not _MOJIBAKE.search(t):
        return t
    try:
        arreglado = t.encode("latin-1").decode("utf-8")
        return arreglado if arreglado and "�" not in arreglado else t
    except (UnicodeEncodeError, UnicodeDecodeError):
        return t


PGO_CUMPLE_COLS = {
    "nombre viajero": "nombre", "nombre": "nombre", "viajero": "nombre",
    "cumpleanos": "cumple", "cumpleaños": "cumple", "fecha": "cumple",
    "habitacion": "hab", "habitación": "hab",
    "n confirmacion": "conf", "n confirmación": "conf",
}


def parse_birthday(rows):
    """Reporte de cumpleaños → {nombre_normalizado: 'DD-MM'}.

    El cruce va por NOMBRE y no por habitación: el reporte trae el mes entero
    (gente que ya se fue o todavía no llega) y una de cada cinco filas viene
    sin habitación. Con el mojibake ya reparado en _pgo_read_report, los
    nombres de los dos reportes normalizan igual.
    """
    out = {}
    for raw in rows:
        r = _remap(raw, PGO_CUMPLE_COLS)
        nombre = (r.get("nombre") or "").strip()
        m = re.search(r"(\d{1,2})[-/](\d{1,2})", str(r.get("cumple") or ""))
        if not nombre or not m:
            continue
        out[norm_key(nombre)] = f"{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return out


# Al pie del reporte de comedor hay una tabla chica "Comida | Hoy | Mañana".
# Es la ÚNICA fuente de los cubiertos de HOY: el detalle por grupo de arriba
# describe MAÑANA. Verificado el 2026-08-21 contra el propio PGO — la suma de
# las columnas por grupo daba exacto la columna Mañana (dt 9 · dr 70 · alm 54 ·
# cena 46) mientras Hoy decía 0 · 67 · 61 · 79. Por eso "79 en el lodge" y
# "46 comen" convivían en la misma pantalla: eran dos días distintos.
_PGO_COMEDOR_RESUMEN_JS = """
  () => {
    const norm = s => (s||'').replace(/\\s+/g,' ').trim();
    const low  = s => norm(s).toLowerCase();
    for (const t of document.querySelectorAll('table')) {
      const txt = low(t.textContent);
      if (!txt.includes('cena') || !txt.includes('desayuno')) continue;
      if (!txt.includes('hoy')) continue;
      if (!txt.includes('mañana') && !txt.includes('manana')) continue;
      return [...t.querySelectorAll('tr')]
        .map(tr => [...tr.children].map(c => norm(c.textContent)))
        .filter(f => f.length >= 2);
    }
    return null;
  }
"""

# Etiqueta del reporte → campo interno. "desayuno temprano" se resuelve antes
# que "desayuno" porque el match es exacto sobre la etiqueta normalizada.
_COMEDOR_RESUMEN_FILAS = {
    "desayuno temprano":   "dt",
    "desayuno":            "dr",
    "almuerzo hotel":      "almuerzos",
    "full":                "full",
    "almuerzo en terreno": "terreno",
    "almuerzo terreno":    "terreno",
    "cena":                "cena",
}


def _pgo_comedor_resumen(page):
    """La tabla del pie tal cual, o None."""
    try:
        return page.evaluate(_PGO_COMEDOR_RESUMEN_JS)
    except Exception:
        return None


def _pgo_forzar_fecha(page, fecha):
    """Fija la fecha como lo haría un dedo: abriendo el calendario y tocando el día.

    Tipear + Enter deja el input con el texto correcto pero no siempre dispara
    el evento que Vue escucha, así que el componente nunca se entera y la
    grilla no se recarga. Dos mecanismos distintos al de _pgo_set_date:
    1) el setter nativo del input + eventos input/change (lo que espera Vue);
    2) el click sobre la celda del día en el calendario de Element UI.
    """
    try:
        dia = int(str(fecha).split("-")[0])
    except (ValueError, IndexError):
        return False
    try:
        page.locator("input[data-pgo-date='1']").first.click(timeout=5000)
        page.wait_for_timeout(500)
    except Exception:
        pass
    try:
        return bool(page.evaluate("""
          ([fecha, dia]) => {
            const el = document.querySelector("input[data-pgo-date='1']");
            if (el) {
              const setter = Object.getOwnPropertyDescriptor(
                window.HTMLInputElement.prototype, 'value').set;
              setter.call(el, fecha);
              el.dispatchEvent(new Event('input',  {bubbles: true}));
              el.dispatchEvent(new Event('change', {bubbles: true}));
            }
            // Celda del día en el calendario abierto: se excluyen los días de
            // los meses vecinos, que muestran el mismo número.
            const vis = n => n && n.offsetParent !== null;
            for (const td of document.querySelectorAll('td')) {
              if (!vis(td)) continue;
              const cls = td.className || '';
              if (!/available|current/.test(cls)) continue;
              if (/prev-month|next-month|disabled/.test(cls)) continue;
              if ((td.innerText || '').trim() !== String(dia)) continue;
              (td.querySelector('span,div') || td).click();
              return true;
            }
            return !!el;
          }
        """, [fecha, dia]))
    except Exception:
        return False


def _pgo_refrescar_js(page):
    """Click a REFRESCAR despachado desde el DOM, sobre el ancestro clickeable.

    Playwright reporta "clickeado" aunque el click caiga en un <span> interior
    que no dispara nada: en /comedor eso dejaba la grilla en la fecha por
    defecto con el input ya mostrando la pedida — el input decía 21, la tabla
    era del 22, y la post-condición (que sólo mira el input) daba OK.
    """
    try:
        return bool(page.evaluate("""
          (texto) => {
            const rx = new RegExp(texto, 'i');
            const vis = el => el && el.offsetParent !== null;
            for (const el of document.querySelectorAll('button,a,span,div,input[type=button],input[type=submit]')) {
              if (!vis(el)) continue;
              const t = (el.innerText || el.value || '').trim();
              if (!rx.test(t) || t.length > 40) continue;
              const target = el.closest('button,a,[role=button]') || el;
              target.click();
              return true;
            }
            return false;
          }
        """, PGO_SEL_REFRESH))
    except Exception:
        return False


def parse_comedor_resumen(filas):
    """Tabla del pie → (totales_hoy, totales_manana). (None, None) si no está.

    `almuerzos` es sólo "Almuerzo Hotel": los cubiertos que se sirven en el
    comedor. "Full" y "Almuerzo en Terreno" van aparte — esa gente come, pero
    no en el salón, y sumarlos inflaría lo que se manda a cocina.
    """
    if not filas:
        return None, None
    i_hoy = i_man = None
    dias = {"hoy": {}, "manana": {}}
    for fila in filas:
        cols = [norm_key(c) for c in fila]
        if i_hoy is None and "hoy" in cols:            # fila de encabezado
            i_hoy = cols.index("hoy")
            i_man = next((i for i, c in enumerate(cols) if c.startswith("manana")), None)
            continue
        campo = _COMEDOR_RESUMEN_FILAS.get(cols[0])
        if not campo or i_hoy is None or i_hoy >= len(fila):
            continue
        dias["hoy"][campo] = _to_int(fila[i_hoy])
        if i_man is not None and i_man < len(fila):
            dias["manana"][campo] = _to_int(fila[i_man])
    if not dias["hoy"]:
        return None, None
    for d in dias.values():
        if d:
            d["desayunos"] = d.get("dt", 0) + d.get("dr", 0)
    return dias["hoy"], (dias["manana"] or None)


def parse_comedor(rows):
    """Filas del reporte → grupos + totales por servicio.

    OJO: el detalle por grupo es el de MAÑANA (ver _PGO_COMEDOR_RESUMEN_JS).
    Los totales de HOY salen de parse_comedor_resumen().
    """
    grupos, tot = [], {"dt": 0, "dr": 0, "almuerzos": 0, "cena": 0, "n": 0}
    for raw in rows:
        r = _remap(raw, PGO_COMEDOR_COLS)
        n = _to_int(r.get("n"))
        if not n and not (r.get("grupo") or r.get("habs")):
            continue
        habs = [h.zfill(2) for h in re.findall(r"\d+", str(r.get("habs") or ""))]
        g = {
            "grupo": fix_mojibake(r.get("grupo")).strip(),
            "habs":  habs,
            "n":     n,
            "dt":    _to_int(r.get("dt")),
            "dr":    _to_int(r.get("dr")),
            "almuerzos": _to_int(r.get("almuerzos")),
            "cena":  _to_int(r.get("cena")),
        }
        mov = str(r.get("mov") or "").strip()
        if mov:
            g["mov"] = mov            # "IN 09:45" — hora PLANIFICADA, redondeada
        obs = fix_mojibake(r.get("obs")).strip()
        if obs:
            g["obs"] = obs
        for k in ("dt", "dr", "almuerzos", "cena", "n"):
            tot[k] += g[k] if k != "n" else n
        grupos.append(g)
    tot["desayunos"] = tot["dt"] + tot["dr"]
    return {"grupos": grupos, "totales": tot}


def pgo_probe_arrival(page, date_str):
    """¿Qué campo marca la llegada AL LODGE y no la salida del vuelo?

    'arrivalTransportDatetime' puede ser la hora en que el transporte recoge en
    Calama — y de Calama a San Pedro hay más de una hora. Contar a alguien que
    todavía va en la ruta infla el almuerzo. Esta sonda lista todos los campos
    de hora del tipo y muestra sus valores para poder compararlos entre sí.
    Sólo horas, nunca ligadas a un nombre.
    """
    for tipo, lista in (("TypeTravellerIn", "travellerIn"), ("TypeTravellerOut", "travellerOut")):
        _probe_tipo(page, date_str, tipo, lista)


def _probe_tipo(page, date_str, tipo, lista):
    q = """{ __type(name: "%s") { fields { name type { name kind ofType { name } } } } }""" % tipo
    try:
        res = pgo_graphql(page, q)
        campos = [f["name"] for f in
                  (((res.get("data") or {}).get("__type") or {}).get("fields") or [])]
    except Exception as e:
        print(f"[probe] no pude introspeccionar {tipo}: {e}")
        return
    if not campos:
        print(f"[probe] {tipo}: sin campos (¿el tipo no existe?)")
        return
    print(f"\n[probe] ══ {tipo} ══")
    rx = re.compile(r"arriv|depart|checkin|checkout|check_in|check_out|transport|flight|hour|hora|time|datetime|llegad|salid|ingres", re.I)
    cand = [c for c in campos if rx.search(c)]
    print(f"[probe] {tipo}: {len(campos)} campos · {len(cand)} candidatos de hora")
    print(f"[probe] candidatos: {cand}")
    if not cand:
        return
    # Pedirlos todos juntos: si uno no es escalar, GraphQL lo dice y se descarta.
    sel = " ".join(cand)
    q2 = """query ($hotelId: ID!, $date: Date!) {
              reportInOut(hotelId: $hotelId, date: $date) { %s { room %s } }
            }""" % (lista, sel)
    try:
        res2 = pgo_graphql(page, q2, {"hotelId": str(PGO_HOTEL_ID), "date": date_str})
    except Exception as e:
        print(f"[probe] la query ampliada falló: {e}")
        return
    if res2.get("errors"):
        print(f"[probe] errores (campos no escalares se descartan): {str(res2['errors'])[:400]}")
    filas = (((res2.get("data") or {}).get("reportInOut") or {}).get(lista) or [])
    print(f"[probe] {len(filas)} filas en {lista}. Valores por campo (sin habitación):")
    for c in cand:
        vals = [str(r.get(c)) for r in filas if r.get(c) not in (None, "", "None")]
        if vals:
            print(f"[probe]   {c:34} {len(vals):>2} con dato · {vals[:4]}")
        else:
            print(f"[probe]   {c:34}  0 con dato")


def pgo_fetch_inout(page, date_str):
    """reportInOut del día → {hab: {inAt, outAt, ...}} con HORAS reales.

    Se cruza por HABITACIÓN, no por nombre: el movimiento es de la reserva
    (todos los de una hab suben a la misma van), y cruzar por nombre es
    justo lo que rompe el mojibake de PGO.
    """
    q = """query ($hotelId: ID!, $date: Date!) {
             reportInOut(hotelId: $hotelId, date: $date) {
               cantTravellerIn cantTravellerOut cantTravellerTodayNight
               travellerIn { %s }
               travellerOut { %s }
             }
           }""" % (_INOUT_FIELDS, _INOUT_FIELDS)
    try:
        res = pgo_graphql(page, q, {"hotelId": str(PGO_HOTEL_ID), "date": date_str})
    except Exception as e:
        print(f"[sync-viajeros] reportInOut: no se pudo consultar ({type(e).__name__}: {e})")
        return {}, {}
    if res.get("errors"):
        print(f"[sync-viajeros] reportInOut devolvió errores: {str(res['errors'])[:300]}")
    data = (res.get("data") or {}).get("reportInOut") or {}
    if not data:
        return {}, {}
    tot = {k: data.get(k) for k in ("cantTravellerIn", "cantTravellerOut", "cantTravellerTodayNight")}
    horas = {}
    for clave, lista in (("in", data.get("travellerIn") or []),
                         ("out", data.get("travellerOut") or [])):
        for r in lista:
            hab_raw = str(r.get("room") or "").strip()
            hab = re.sub(r"\D", "", hab_raw).zfill(2) if re.search(r"\d", hab_raw) else hab_raw
            if not hab:
                continue
            e = horas.setdefault(hab, {})
            # checkin/checkout son las horas en el LODGE; los *TransportDatetime
            # son los VUELOS en Calama (verificado con la sonda: LA 144 aterriza
            # 07:07 y el checkin es 09:55; un checkout de 08:00 vuela 11:11).
            # Contar por el vuelo sumaría gente que va en la ruta y descontaría
            # a quien todavía está desayunando acá.
            if clave == "in":
                e["inAt"]  = _iso_dt(r.get("checkin"))
                e["inSrc"] = "checkin"
                vuelo = _iso_dt(r.get("arrivalTransportDatetime"))
                if vuelo:
                    e["inFlightAt"] = vuelo          # informativo: "viene volando"
                    e["inFlight"] = _vuelo(r.get("arrivalTransportCarrier"),
                                           r.get("arrivalTransportId"))
            else:
                e["outAt"]  = _iso_dt(r.get("checkout"))
                e["outSrc"] = "checkout"
                vuelo = _iso_dt(r.get("departureTransportDatetime"))
                if vuelo:
                    e["outFlightAt"] = vuelo
                    e["outFlight"] = _vuelo(r.get("departureTransportCarrier"),
                                            r.get("departureTransportId"))
    print(f"[sync-viajeros] reportInOut: {tot} · {len(horas)} habitaciones con movimiento")
    return horas, tot


def pgo_probe_roster(page, date_str):
    """¿Puede la API reemplazar al scraping del Reporte Geos?

    No basta con que exista una query: tiene que devolver EL MISMO roster. Esta
    sonda busca las queries candidatas, muestra sus argumentos y campos, y pide
    los datos para poder contrastarlos contra las filas del HTML.
    """
    # 1) qué queries hay que huelan a roster de in-house
    q = """{ __schema { queryType { fields {
              name
              args { name type { name kind ofType { name kind } } }
              type { name kind ofType { name kind } }
            } } } }"""
    try:
        res = pgo_graphql(page, q)
        fields = (((res.get("data") or {}).get("__schema") or {}).get("queryType") or {}).get("fields") or []
    except Exception as e:
        print(f"[roster] no pude introspeccionar el schema: {e}")
        return
    rx = re.compile(r"inhouse|in_house|traveller|guest|huesped|roster|reservation", re.I)
    cand = [f for f in fields if rx.search(f["name"])]
    print(f"[roster] {len(fields)} queries en el schema · {len(cand)} candidatas:")
    for f in cand:
        args = ", ".join(f"{a['name']}: {(a['type'].get('name') or (a['type'].get('ofType') or {}).get('name') or a['type'].get('kind'))}"
                         for a in (f.get("args") or []))
        t = f.get("type") or {}
        tn = t.get("name") or (t.get("ofType") or {}).get("name") or t.get("kind")
        print(f"[roster]   {f['name']}({args}) -> {tn}")

    # 2) los campos de ReservationType, que es lo que devuelve travellersInhouse
    q2 = """{ __type(name: "ReservationType") { fields { name
              type { name kind ofType { name kind } } } } }"""
    try:
        r2 = pgo_graphql(page, q2)
        campos = (((r2.get("data") or {}).get("__type") or {}).get("fields") or [])
    except Exception as e:
        print(f"[roster] no pude leer ReservationType: {e}")
        return
    escalares, objetos = [], []
    for c in campos:
        t = c["type"]; kind = t.get("kind"); nom = t.get("name") or (t.get("ofType") or {}).get("name")
        k2 = (t.get("ofType") or {}).get("kind") or kind
        (objetos if k2 in ("OBJECT", "LIST") or (nom or "").endswith("Type") else escalares).append(c["name"])
    print(f"[roster] ReservationType: {len(campos)} campos · {len(escalares)} escalares")
    print(f"[roster]   escalares: {escalares}")
    print(f"[roster]   anidados : {objetos}")

    # 3) pedir el roster real y contar, para contrastarlo con el HTML
    rx_util = re.compile(r"room|habit|name|nombre|age|edad|nationality|nac|group|grupo|checkin|checkout|status|confirmation|pax|guest|diet|obs|comment", re.I)
    sel = [c for c in escalares if rx_util.search(c)] or escalares[:20]
    q3 = """query ($hotelId: Int!, $date: Date!) {
              travellersInhouse(hotelId: $hotelId, date: $date) { %s }
            }""" % " ".join(sel)
    try:
        r3 = pgo_graphql(page, q3, {"hotelId": PGO_HOTEL_ID, "date": date_str})
    except Exception as e:
        print(f"[roster] la query falló: {e}")
        return
    if r3.get("errors"):
        print(f"[roster] errores: {str(r3['errors'])[:400]}")
    filas = (r3.get("data") or {}).get("travellersInhouse") or []
    print(f"[roster] travellersInhouse devolvió {len(filas)} filas (campos pedidos: {sel})")
    for c in sel:
        vals = [str(f.get(c)) for f in filas if f.get(c) not in (None, "", "None")]
        if vals:
            print(f"[roster]   {c:26} {len(vals):>3} con dato · {[_mask_value(v)[:22] for v in vals[:3]]}")


# Campos del roster por API. La reserva manda hab y fechas; la persona, sus
# datos. Las observaciones NO salen de acá: medido el 2026-08-17, los campos de
# dieta de la API traen 4-5 casos contra 9 del reporte HTML — migrarlas perdería
# restricciones. Ver §4.2.
# `confirmationNumber` es el CRS que la oficina escribe en el nombre de los
# archivos de pasaporte: UNO POR VIAJERO (sondeo `--explore crs` 2026-11-04:
# 99/99 distintos, cada acompañante el suyo; `partyCode` es el compartido).
# Va en la misma query: cero llamadas nuevas a PGO.
PGO_ROSTER_QUERY = """query ($hotelId: Int!, $date: Date!) {
  travellersInhouse(hotelId: $hotelId, date: $date) {
    room checkin checkout confirmationNumber
    traveller { firstName lastName age nationality nationalityName group }
  }
}"""


def pgo_fetch_roster(page, date_str):
    """Roster de in-house por GraphQL → (filas, nacnames, crs).

    Las filas van en el formato de SEED_ROWS. `nacnames` es
    {nombre_normalizado: 'Brasil'} y `crs` es {nombre_normalizado: '1234567'};
    viajan aparte para no tocar la tupla de 8 campos, que la comparten
    SEED_ROWS, parse_pgo y cruzar_obs_comedor.

    Reemplaza al scraping del Reporte Geos. Verificado contra el HTML nombre por
    nombre y habitación por habitación: 70/70 idénticos (§4.2).
    """
    res = pgo_graphql(page, PGO_ROSTER_QUERY, {"hotelId": PGO_HOTEL_ID, "date": date_str})
    if res.get("errors"):
        print(f"[roster] errores: {str(res['errors'])[:300]}")
    filas = (res.get("data") or {}).get("travellersInhouse") or []
    out, nacnames, crs = [], {}, {}
    for f in filas:
        conf = re.sub(r"\D", "", str(f.get("confirmationNumber") or ""))
        hab_raw = str(f.get("room") or "")
        digits = re.sub(r"\D", "", hab_raw)
        hab = digits.zfill(2) if digits else hab_raw.strip()
        ind  = _iso_dt(f.get("checkin"))[:10]
        outd = _iso_dt(f.get("checkout"))[:10]
        t = f.get("traveller")
        for tr in (t if isinstance(t, list) else [t]):
            if not isinstance(tr, dict):
                continue
            nombre = " ".join(str(tr.get(k) or "").strip()
                              for k in ("firstName", "lastName")).strip()
            if not nombre:
                continue
            nombre = fix_mojibake(nombre)
            nn = fix_mojibake(tr.get("nationalityName")).strip()
            if nn:
                nacnames[norm_key(nombre)] = nn
            if conf:
                crs[norm_key(nombre)] = conf
            out.append((hab, nombre, _to_int(tr.get("age")),
                        str(tr.get("nationality") or "").strip().upper(),
                        str(tr.get("group") or "").strip(), ind, outd, ""))
    print(f"[sync-viajeros] roster (API): {len(out)} viajeros en {len({r[0] for r in out})} "
          f"habitaciones · {len(nacnames)} con nombre de país · {len(crs)} con CRS")
    return out, nacnames, crs


def pgo_fetch_llegadas(page, fecha_man, crs_hoy):
    """Quienes llegan MAÑANA, con su CRS → lista para `doc["llegadas"]`.

    Lo necesita el rotulador de pasaportes: la oficina escanea a veces el día
    antes, y el archivo se nombra con el CRS. Es la misma query del roster
    (travellersInhouse) con la fecha de mañana: una consulta más por corrida,
    sin campos nuevos. Se queda con los que tienen check-in ese día y que no
    estén ya en el roster de hoy (`crs_hoy`).

    Las de HOY no hacen falta: el sondeo `--explore llegadas` (2026-11-05, a
    mediodía) mostró que travellersInhouse(hoy) ya trae a todos los que llegan
    hoy, antes del check-in (16/16 con CRS, nombre y hab). reportInOut, en
    cambio, va por reserva e incluye canceladas: no sirve para esto.
    Mañana: 23/23 con CRS y nombre; la hab puede faltar (19/23) → "".

    No van a `habs`: el corcho no tiene que mostrarlos en casa antes de tiempo.
    El pid se arma igual que en build_doc (por nombre), así la foto subida hoy
    sigue siendo de ellos cuando mañana entren al roster.
    """
    res = pgo_graphql(page, PGO_ROSTER_QUERY, {"hotelId": PGO_HOTEL_ID, "date": fecha_man})
    if res.get("errors"):
        print(f"[llegadas] errores: {str(res['errors'])[:300]}")
    out, vistos = [], set()
    for f in (res.get("data") or {}).get("travellersInhouse") or []:
        conf = re.sub(r"\D", "", str(f.get("confirmationNumber") or ""))
        ind = _iso_dt(f.get("checkin"))[:10]
        if ind != fecha_man or not conf or conf in crs_hoy or conf in vistos:
            continue
        hab_raw = str(f.get("room") or "")
        digits = re.sub(r"\D", "", hab_raw)
        hab = fb_key(digits.zfill(2) if digits else hab_raw.strip()) if (digits or hab_raw.strip()) else ""
        t = f.get("traveller")
        for tr in (t if isinstance(t, list) else [t]):
            if not isinstance(tr, dict):
                continue
            nombre = fix_mojibake(" ".join(str(tr.get(k) or "").strip()
                                           for k in ("firstName", "lastName")).strip())
            if not nombre:
                continue
            vistos.add(conf)
            ll = {"pid": pid_de(nombre), "nombre": nombre, "crs": conf,
                  "hab": hab, "in": ind, "out": _iso_dt(f.get("checkout"))[:10],
                  "nac": str(tr.get("nationality") or "").strip().upper()}
            nn = fix_mojibake(tr.get("nationalityName")).strip()
            if nn and nn.upper() != ll["nac"]:
                ll["nacName"] = nn
            # El grupo (nombre de party) ya viene en la query: lo usa la
            # plantilla "Transfer de llegada" de Recepción (ARCHITECTURE §3.6).
            gr = str(tr.get("group") or "").strip()
            if gr:
                ll["grupo"] = gr
            out.append(ll)
    print(f"[sync-viajeros] llegadas de mañana ({fecha_man}): {len(out)} con CRS · "
          f"{sum(1 for x in out if x['hab'])} con hab asignada")
    return out


def pgo_compara_roster(api_rows, html_rows):
    """Compara las filas de las dos vías, campo por campo. Sólo diagnóstico."""
    def key(r): return norm_key(r[1])
    A = {key(r): r for r in api_rows}
    H = {key(r): r for r in html_rows}
    print(f"[cmp] API {len(api_rows)} filas · HTML {len(html_rows)} filas")
    print(f"[cmp] sólo API: {len(set(A)-set(H))} · sólo HTML: {len(set(H)-set(A))}")
    campos = ["hab", "nombre", "edad", "nac", "grupo", "in", "out"]
    difs = {c: 0 for c in campos}
    ejemplos = {}
    for k in set(A) & set(H):
        for i, c in enumerate(campos):
            a, h = A[k][i], H[k][i]
            if str(a).strip() != str(h).strip():
                difs[c] += 1
                ejemplos.setdefault(c, (str(a)[:24], str(h)[:24]))
    for c in campos:
        ej = f"  ej API={ejemplos[c][0]!r} HTML={ejemplos[c][1]!r}" if c in ejemplos else ""
        print(f"[cmp]   {c:8} difieren en {difs[c]:>3} de {len(set(A)&set(H))}{ej}")
    return difs


def pgo_probe_dietas(page, date_str, dietas_rows=None):
    """¿Los campos de dieta de TravellerType vienen poblados?

    Hoy las restricciones salen de parsear texto libre del reporte de Dietas con
    regex. Si estos campos traen el dato ESTRUCTURADO por persona, se deja de
    adivinar. Perfila cobertura y forma; el contenido va enmascarado salvo los
    booleanos y los códigos cortos, que es lo que define si sirven.
    """
    CAMPOS = ["hasFoodReq", "dietReq", "dietReqObs", "foodRestrictions",
              "hasMedicalReq", "healthCondition", "otherMedicalConditions",
              "medReqObs", "observation", "allConditionsHtml"]
    q = """query ($hotelId: Int!, $date: Date!) {
             travellersInhouse(hotelId: $hotelId, date: $date) {
               room traveller { firstName %s }
             }
           }""" % " ".join(CAMPOS)
    try:
        r = pgo_graphql(page, q, {"hotelId": PGO_HOTEL_ID, "date": date_str})
    except Exception as e:
        print(f"[dietas] la query falló: {e}"); return
    if r.get("errors"):
        print(f"[dietas] errores: {str(r['errors'])[:400]}")
    filas = (r.get("data") or {}).get("travellersInhouse") or []
    pers = []
    for f in filas:
        t = f.get("traveller")
        for tr in (t if isinstance(t, list) else [t]):
            if isinstance(tr, dict): pers.append(tr)
    print(f"[dietas] ══ {len(pers)} personas ══")
    for c in CAMPOS:
        vals = [tr.get(c) for tr in pers if tr.get(c) not in (None, "", "None", False, [], "[]")]
        if not vals:
            print(f"[dietas]   {c:24}   0 con dato"); continue
        # booleanos y códigos cortos se muestran tal cual; el texto libre se enmascara
        def _v(x):
            xs = str(x)
            return xs if (isinstance(x, bool) or len(xs) <= 14) else _mask_value(xs)[:44]
        largos = [len(str(x)) for x in vals]
        print(f"[dietas]   {c:24} {len(vals):>3} con dato · len max {max(largos):>4} · {[_v(x) for x in vals[:3]]}")
    # ¿coincide con lo que hoy leemos del reporte de Dietas?
    if dietas_rows is not None:
        print(f"[dietas] el reporte HTML de Dietas trae {len(dietas_rows)} filas hoy")
        con = sum(1 for tr in pers if tr.get("hasFoodReq") or tr.get("dietReq")
                  or tr.get("foodRestrictions") or tr.get("dietReqObs"))
        print(f"[dietas] la API marca con requerimiento alimentario: {con} personas")


# Lo que puede llamarse una exploración en PGO. Amplio a propósito: la sonda
# es de descubrimiento y un falso positivo sólo cuesta una línea de log, pero
# un nombre que no se buscó cuesta otra corrida entera contra el portal.
_RX_EXPLORACION = re.compile(
    r"excursion|exploracion|exploration|activit|actividad|tour|program|"
    r"itinerar|booking|reserva|servicio|service|guide|guia", re.I)


def _gql_escalares(page, tipo):
    """Campos ESCALARES de un tipo GraphQL → [(nombre, tipo)]. [] si no existe.

    Sólo escalares: pedir un campo objeto sin subselección devuelve `errors` y
    `data:null`, y eso se ve idéntico a "hoy no hay datos" (§4.2).
    """
    q = '''{ __type(name: "%s") { fields { name
             type { name kind ofType { name kind ofType { name kind } } } } } }''' % tipo
    try:
        r = pgo_graphql(page, q)
    except Exception as e:
        print(f"[explora] {tipo}: no pude introspeccionarlo ({e})")
        return []
    campos = (((r.get("data") or {}).get("__type") or {}).get("fields") or [])
    out = []
    for c in campos:
        tn = _gql_tname(c["type"])
        if tn.strip("[]!") in _GQL_ESCALARES:
            out.append((c["name"], tn))
    print(f"[explora] ── {tipo}: {len(campos)} campos · {len(out)} escalares")
    print(f"[explora]    escalares: {[n for n, _ in out]}")
    objetos = [f"{c['name']}:{_gql_tname(c['type'])}" for c in campos
               if _gql_tname(c["type"]).strip("[]!") not in _GQL_ESCALARES]
    if objetos:
        print(f"[explora]    anidados : {objetos}")
    return out


def _gql_muestra(page, etiqueta, query, variables, ruta):
    """Corre una query y perfila el resultado SIN mostrar nombres propios."""
    try:
        r = pgo_graphql(page, query, variables)
    except Exception as e:
        print(f"[explora] {etiqueta}: la llamada falló ({type(e).__name__}: {e})")
        return
    if r.get("errors"):
        # Un campo inválido tumba la respuesta entera: sin esto se depura a ciegas.
        print(f"[explora] {etiqueta}: errores → {str(r['errors'])[:300]}")
    filas = (r.get("data") or {}).get(ruta)
    if isinstance(filas, dict):
        filas = [filas]
    filas = filas or []
    print(f"[explora] {etiqueta}: {len(filas)} filas")
    if not filas:
        return
    # Un nivel de aplanado: sin esto un `traveller` anidado se enmascara como
    # bloque y se pierden los nombres de los subcampos, que son justamente los
    # que dicen si la exploración se puede atar a una persona y a una hab.
    planas = []
    for f in filas:
        if not isinstance(f, dict):
            continue
        p = {}
        for k, v in f.items():
            if isinstance(v, dict):
                for k2, v2 in v.items():
                    p[f"{k}.{k2}"] = v2
            else:
                p[k] = v
        planas.append(p)
    filas = planas
    claves = sorted({k for f in filas if isinstance(f, dict) for k in f})
    for k in claves:
        vals = [f.get(k) for f in filas if isinstance(f, dict) and f.get(k) not in (None, "", [])]
        if not vals:
            print(f"[explora]    {k:26} 0 con dato")
            continue
        ej = [_mask_value(str(v))[:34] for v in vals[:3]]
        print(f"[explora]    {k:26} {len(vals):>3} con dato · {ej}")


_CRS_CAMPO = re.compile(
    r"confirm|crs|reserv|resv|opera|profile|perfil|folio|booking|locator|"
    r"number|numero|code|codigo", re.I)


def _crs_forma(v):
    """'12345678' -> '8 dígitos'. Sólo la FORMA: el valor nunca se imprime."""
    s = str(v).strip()
    tipo = "dígitos" if s.isdigit() else ("alfanum" if s.isalnum() else "mixto")
    return f"{len(s)} {tipo}"


def pgo_probe_llegadas(page, date_str):
    """¿Dónde están los CRS de quienes LLEGAN hoy y mañana?

    El rotulador de pasaportes tiene que poder nombrar el escaneo de alguien
    que todavía no hizo check-in (la oficina escanea a la llegada, a veces el
    día antes). Preguntas:
      1. ¿travellersInhouse(hoy) ya incluye a las llegadas de hoy, o sólo a
         quien hizo check-in? (se compara contra reportInOut.travellerIn)
      2. ¿travellersInhouse(mañana) trae a las llegadas de mañana con CRS,
         nombre y hab? (la hab puede no estar asignada todavía)

    Poco ruido: 3 consultas de datos, cero de esquema (las queries y campos
    son los que el sync ya usa). Sólo conteos, nunca nombres ni números.
    No escribe Firebase.
    """
    print("\n[llegadas] ══ Sondeo de llegadas (hoy y mañana) ══")
    hoy = datetime.date.fromisoformat(date_str)
    man = (hoy + datetime.timedelta(days=1)).isoformat()

    def roster(fecha):
        res = pgo_graphql(page, PGO_ROSTER_QUERY, {"hotelId": PGO_HOTEL_ID, "date": fecha})
        if res.get("errors"):
            print(f"[llegadas] errores en {fecha}: {str(res['errors'])[:300]}")
        pers = []
        for f in (res.get("data") or {}).get("travellersInhouse") or []:
            t = f.get("traveller")
            for tr in (t if isinstance(t, list) else [t]):
                if isinstance(tr, dict):
                    pers.append({
                        "crs": re.sub(r"\D", "", str(f.get("confirmationNumber") or "")),
                        "hab": re.sub(r"\D", "", str(f.get("room") or "")),
                        "in": _iso_dt(f.get("checkin"))[:10],
                        "out": _iso_dt(f.get("checkout"))[:10],
                        "nombre": bool(str(tr.get("firstName") or "").strip()
                                       or str(tr.get("lastName") or "").strip()),
                    })
        return pers

    def resumen(etiqueta, pers, fecha):
        lleg = [p for p in pers if p["in"] == fecha]
        print(f"[llegadas] {etiqueta} ({fecha}): {len(pers)} personas · "
              f"{len(lleg)} con check-in ese día")
        if lleg:
            print(f"[llegadas]   de esas: con CRS {sum(1 for p in lleg if p['crs'])} · "
                  f"con nombre {sum(1 for p in lleg if p['nombre'])} · "
                  f"con hab {sum(1 for p in lleg if p['hab'])} · "
                  f"con OUT {sum(1 for p in lleg if p['out'])} · "
                  f"CRS distintos {len({p['crs'] for p in lleg if p['crs']})}")
        return lleg

    try:
        p_hoy = roster(date_str)
        p_man = roster(man)
    except Exception as e:
        print(f"[llegadas] el roster falló: {type(e).__name__}: {e}")
        return
    l_hoy = resumen("hoy", p_hoy, date_str)
    l_man = resumen("mañana", p_man, man)
    crs_hoy = {p["crs"] for p in p_hoy if p["crs"]}
    print(f"[llegadas] llegadas de mañana que YA están en el roster de hoy: "
          f"{sum(1 for p in l_man if p['crs'] in crs_hoy)} (esperado: 0)")

    # reportInOut del día: ¿las llegadas de hoy están en el roster de hoy?
    q = """query ($hotelId: ID!, $date: Date!) {
             reportInOut(hotelId: $hotelId, date: $date) {
               cantTravellerIn travellerIn { room checkin confirmationNumber arrivalStatus }
             }
           }"""
    try:
        res = pgo_graphql(page, q, {"hotelId": str(PGO_HOTEL_ID), "date": date_str})
    except Exception as e:
        print(f"[llegadas] reportInOut falló: {type(e).__name__}: {e}")
        return
    if res.get("errors"):
        print(f"[llegadas] reportInOut errores: {str(res['errors'])[:300]}")
    data = (res.get("data") or {}).get("reportInOut") or {}
    filas = data.get("travellerIn") or []
    crs_in = [re.sub(r"\D", "", str(r.get("confirmationNumber") or "")) for r in filas]
    estados = {}
    for r in filas:
        k = str(r.get("arrivalStatus"))
        estados[k] = estados.get(k, 0) + 1
    print(f"[llegadas] reportInOut hoy: cantTravellerIn={data.get('cantTravellerIn')} · "
          f"{len(filas)} filas · con CRS {sum(1 for c in crs_in if c)} · "
          f"CRS distintos {len({c for c in crs_in if c})} · arrivalStatus {estados}")
    dentro = sum(1 for c in set(crs_in) if c and c in crs_hoy)
    print(f"[llegadas] de esos CRS, en el roster de hoy: {dentro} · fuera: "
          f"{len({c for c in crs_in if c}) - dentro}")
    print(f"[llegadas] ¿coinciden con los check-in de hoy del roster? "
          f"{len({c for c in crs_in if c} & {p['crs'] for p in l_hoy})} en común")


def pgo_probe_crs(page, date_str):
    """¿Trae PGO el número de confirmación (CRS) de CADA viajero?

    Lo necesita el importador de pasaportes: el archivo se nombra con el CRS
    del viajero y el cruce contra el roster tiene que ser por persona. La
    query del roster devuelve una fila de reserva por persona (§4.2), así que
    el número debería vivir en esa fila — esto lo comprueba antes de pedirlo
    en el sync productivo, donde un campo inexistente tumbaría la query.

    Poco ruido a propósito: 2 consultas de esquema + 1 de datos. Imprime
    nombres de campo, cuántas filas lo traen, cuántos valores distintos y su
    forma (largo, dígitos o no) — NUNCA el valor. No escribe Firebase.
    """
    print("\n[crs] ══ Sondeo del número de confirmación por viajero ══")
    cand = {}
    for tipo in ("ReservationType", "TravellerType"):
        q = ('{ __type(name: "%s") { fields { name type '
             '{ name kind ofType { name kind ofType { name kind } } } } } }' % tipo)
        try:
            campos = ((pgo_graphql(page, q).get("data") or {}).get("__type") or {}).get("fields") or []
        except Exception as e:
            print(f"[crs] {tipo}: error {type(e).__name__}")
            campos = []
        esc = [f["name"] for f in campos
               if _CRS_CAMPO.search(f["name"])
               and _gql_tname(f.get("type")).strip("[]!") in _GQL_ESCALARES]
        print(f"[crs] {tipo}: {len(campos)} campos · candidatos: {esc or '(ninguno)'}")
        cand[tipo] = esc[:15]
    if not any(cand.values()):
        print("[crs] Ningún campo candidato: el CRS no viene por esta query.")
        return
    q = ("query ($hotelId: Int!, $date: Date!) { travellersInhouse(hotelId: $hotelId, date: $date) "
         "{ room %s traveller { firstName %s } } }"
         % (" ".join(cand["ReservationType"]), " ".join(cand["TravellerType"])))
    try:
        res = pgo_graphql(page, q, {"hotelId": PGO_HOTEL_ID, "date": date_str})
    except Exception as e:
        print(f"[crs] la query de datos falló: {type(e).__name__}: {e}")
        return
    if res.get("errors"):
        print(f"[crs] errores: {str(res['errors'])[:400]}")
    filas = (res.get("data") or {}).get("travellersInhouse") or []
    # Una entrada por persona: (hab, {campo: valor}) con los de la reserva y
    # los del viajero juntos (prefijo R. / T.).
    pers = []
    for f in filas:
        r = {f"R.{k}": f.get(k) for k in cand["ReservationType"]}
        t = f.get("traveller")
        for tr in (t if isinstance(t, list) else [t]):
            if isinstance(tr, dict):
                d = dict(r)
                d.update({f"T.{k}": tr.get(k) for k in cand["TravellerType"]})
                pers.append((str(f.get("room") or ""), d))
    print(f"[crs] {date_str}: {len(filas)} filas de reserva · {len(pers)} personas")
    habs = {}
    for hab, _ in pers:
        habs[hab] = habs.get(hab, 0) + 1
    compartidas = [h for h, n in habs.items() if n >= 2]
    print(f"[crs] habitaciones con 2+ personas: {len(compartidas)}")
    for campo in [f"R.{k}" for k in cand["ReservationType"]] + [f"T.{k}" for k in cand["TravellerType"]]:
        vals = [str(d.get(campo)).strip() for _, d in pers
                if d.get(campo) not in (None, "", 0) and str(d.get(campo)).strip()]
        if not vals:
            print(f"[crs]   {campo:32} vacío en todas")
            continue
        formas = {}
        for v in vals:
            formas[_crs_forma(v)] = formas.get(_crs_forma(v), 0) + 1
        # En las habs compartidas: ¿cada acompañante tiene el suyo, o lo comparten?
        propio = comparte = 0
        for h in compartidas:
            vs = [str(d.get(campo)).strip() for hh, d in pers if hh == h and d.get(campo)]
            if len(vs) >= 2:
                if len(set(vs)) == len(vs):
                    propio += 1
                else:
                    comparte += 1
        print(f"[crs]   {campo:32} llenos {len(vals)}/{len(pers)} · distintos {len(set(vals))}"
              f" · forma {formas} · habs compartidas: uno por persona {propio}, compartido {comparte}")


def pgo_probe_exploraciones(page, date_str):
    """¿Por dónde salen las exploraciones del viajero (del día y su histórico)?

    El handbook quiere dos cosas distintas: la exploración DE HOY (para saber
    si vuelve tarde, si lleva box lunch, si desayuna temprano) y el HISTÓRICO
    de la estadía (para conversar con el viajero sobre lo que hizo). Hoy no se
    extrae ninguna de las dos.

    La corrida del 2026-09-15 dejó dos lecciones que esta versión incorpora:
      · La columna del Reporte Geos se llama **`exp`**, no "excursión". Buscarla
        por regex fue el error: ahora se perfilan TODAS las columnas. Ahí
        aparecieron además `historia` y `tipo viajero`, que no estaban
        documentadas en ninguna parte.
      · Mirar "los primeros 6 tipos candidatos" tocó los de guías y nunca
        `ExplorationRegisterType`. Ahora la lista está priorizada y los tipos
        clave se piden por nombre.

    Sólo lee y perfila. Enmascara los valores y NUNCA escribe Firebase.
    """
    print("\n[explora] ══ Sondeo de exploraciones ══")
    hid = str(PGO_HOTEL_ID)

    # 1) Queries del esquema que huelan a exploración.
    q = """{ __schema { queryType { fields {
              name
              args { name type { name kind ofType { name kind } } }
              type { name kind ofType { name kind } }
            } } } }"""
    tipos_cand = []
    try:
        res = pgo_graphql(page, q)
        fields = (((res.get("data") or {}).get("__schema") or {}).get("queryType") or {}).get("fields") or []
    except Exception as e:
        print(f"[explora] no pude introspeccionar el esquema: {e}")
        fields = []
    cand = [f for f in fields if _RX_EXPLORACION.search(f["name"])]
    print(f"[explora] {len(fields)} queries en el esquema · {len(cand)} candidatas:")
    for f in cand:
        args = ", ".join(f"{a['name']}: {_gql_tname(a['type'])}" for a in (f.get("args") or []))
        tn = _gql_tname(f.get("type"))
        print(f"[explora]   {f['name']}({args}) -> {tn}")
        limpio = tn.strip("[]!")
        if limpio and limpio not in tipos_cand:
            tipos_cand.append(limpio)

    # 2) Tipos, PRIORIZADOS. Los que nombran una exploración van primero; los de
    #    guías, reservas y spa quedan al final. Los cuatro de abajo se piden por
    #    nombre aunque no hayan salido arriba: son los que cierran la pregunta.
    fijos = ["ExplorationRegisterType", "DailyProgramType", "FutureExplorationType",
             "BriefTravellerType", "ExplorationType"]
    rx_top = re.compile(r"exploration|dailyprogram|activity", re.I)
    orden = fijos + [t for t in sorted(tipos_cand, key=lambda x: (not rx_top.search(x), x))
                     if t not in fijos]
    escalares = {}
    for tn in orden[:10]:
        esc = _gql_escalares(page, tn)
        if esc:
            escalares[tn] = esc

    # 3) Pedir datos de verdad. La exploración DEL DÍA primero.
    hoy = date_str or datetime.date.today().isoformat()
    er = [n for n, _ in escalares.get("ExplorationRegisterType", [])]
    if er:
        for qname in ("hotelExplorationsDay", "hotelAllExplorationsDay"):
            _gql_muestra(page, f"{qname}({hoy})",
                         """query ($h: ID!, $d: Date!) { %s(hotelId: $h, date: $d) { %s } }"""
                         % (qname, " ".join(er)),
                         {"h": hid, "d": hoy}, qname)

    # 4) El HISTÓRICO: lo mismo sobre un rango que cubra la estadía típica.
    #    FutureExplorationType trae date + name + traveller, que es exactamente
    #    "qué hizo esta persona y cuándo" si el rango mira hacia atrás.
    fe = [n for n, _ in escalares.get("FutureExplorationType", [])]
    bt = [n for n, _ in escalares.get("BriefTravellerType", [])]
    if fe:
        sel = " ".join(fe) + (f" traveller {{ {' '.join(bt)} }}" if bt else "")
        desde = (datetime.date.fromisoformat(hoy) - datetime.timedelta(days=7)).isoformat()
        _gql_muestra(page, f"futureExplorationsOnline({desde}→{hoy})",
                     """query ($h: ID, $a: Date, $b: Date) {
                          futureExplorationsOnline(hotelId: $h, dateStart: $a, dateEnd: $b) { %s }
                        }""" % sel,
                     {"h": hid, "a": desde, "b": hoy}, "futureExplorationsOnline")

    # 5) La vía conocida: el Reporte Geos. Se perfilan TODAS las columnas —
    #    adivinar el nombre por regex ya costó una corrida.
    try:
        fecha = datetime.date.fromisoformat(date_str).strftime(PGO_DATE_FMT) if date_str else None
        filas = _pgo_read_report(page, PGO_GEOS_PATH, fecha)
        _pgo_profile("report-geos (todas las columnas)", filas, muestras=4)
        for c in ("exp", "historia", "tipo viajero"):
            vals = [r.get(c, "") for r in filas if str(r.get(c, "")).strip()]
            if not vals:
                continue
            con_hora  = sum(1 for v in vals if re.search(r"\d{1,2}:\d{2}", str(v)))
            con_turno = sum(1 for v in vals if re.search(r"\b(AM|PM)\b", str(v), re.I))
            print(f"[explora] columna {c!r}: {len(vals)}/{len(filas)} con dato · "
                  f"con hora {con_hora} · con AM/PM {con_turno}")
    except Exception as e:
        print(f"[explora] no pude perfilar el Reporte Geos: {type(e).__name__}: {e}")

    print("[explora] ══ fin del sondeo · Firebase NO fue tocado ══")


def pgo_cruce_roster(page, date_str, geos_rows):
    """Cruza el roster de la API contra el del HTML, NOMBRE POR NOMBRE.

    El volumen coincidiendo no alcanza: si el desglose por persona difiere, los
    totales igual cuadran pero cada dieta se le asigna a otro. Por eso el
    criterio de migración es que las dos listas de nombres sean idénticas.
    """
    # 1) ¿qué campos tiene el traveller anidado?
    for tn in ("TravellerType",):
        q = '{ __type(name: "%s") { fields { name type { name kind ofType { name kind } } } } }' % tn
        try:
            r = pgo_graphql(page, q)
            campos = (((r.get("data") or {}).get("__type") or {}).get("fields") or [])
        except Exception as e:
            print(f"[cruce] no pude leer {tn}: {e}"); return
        esc = []
        for c in campos:
            t = c["type"]; nom = t.get("name") or (t.get("ofType") or {}).get("name") or ""
            k = (t.get("ofType") or {}).get("kind") or t.get("kind")
            if k not in ("OBJECT", "LIST") and not nom.endswith("Type"):
                esc.append(c["name"])
        print(f"[cruce] {tn}: {len(campos)} campos · escalares: {esc}")
    rx = re.compile(r"^(name|firstName|lastName|fullName|nombre|apellido|age|edad|birth|nationality|nacionalidad|country|gender|document)", re.I)
    sel = [c for c in esc if rx.search(c)] or esc[:12]
    print(f"[cruce] campos de persona elegidos: {sel}")

    # 2) roster por API, bajando al traveller
    q2 = """query ($hotelId: Int!, $date: Date!) {
              travellersInhouse(hotelId: $hotelId, date: $date) {
                room guestCount checkin checkout
                traveller { %s }
              }
            }""" % " ".join(sel)
    try:
        r2 = pgo_graphql(page, q2, {"hotelId": PGO_HOTEL_ID, "date": date_str})
    except Exception as e:
        print(f"[cruce] la query anidada falló: {e}"); return
    if r2.get("errors"):
        print(f"[cruce] errores: {str(r2['errors'])[:400]}")
    filas = (r2.get("data") or {}).get("travellersInhouse") or []
    if not filas:
        print("[cruce] sin filas: no se puede comparar."); return

    # 3) armar la lista de personas de la API
    def _nom(tr):
        if not isinstance(tr, dict): return ""
        for k in ("fullName", "name", "nombre"):
            if tr.get(k): return str(tr[k])
        a = " ".join(str(tr.get(k) or "") for k in ("firstName", "lastName") if tr.get(k))
        return a.strip()
    api = []
    for f in filas:
        t = f.get("traveller")
        for tr in (t if isinstance(t, list) else [t]):
            n = _nom(tr)
            if n:
                api.append((norm_key(fix_mojibake(n)), re.sub(r"\D", "", str(f.get("room") or "")).zfill(2)))
    html = []
    for r in (_remap(x, PGO_GEOS_COLS) for x in geos_rows):
        n = (r.get("nombre") or "").strip()
        if n:
            html.append((norm_key(n), re.sub(r"\D", "", str(r.get("hab") or "")).zfill(2)))

    sa, sh = {x[0] for x in api}, {x[0] for x in html}
    print(f"[cruce] ══ API {len(api)} personas · HTML {len(html)} personas ══")
    print(f"[cruce] sólo en API : {len(sa - sh)}")
    print(f"[cruce] sólo en HTML: {len(sh - sa)}")
    for n in sorted(sa - sh)[:6]: print(f"[cruce]    +API  {_mask_value(n)}")
    for n in sorted(sh - sa)[:6]: print(f"[cruce]    +HTML {_mask_value(n)}")
    da, dh = dict(api), dict(html)
    dif_hab = [n for n in (sa & sh) if da.get(n) != dh.get(n)]
    print(f"[cruce] misma persona, HABITACIÓN distinta: {len(dif_hab)}")
    for n in dif_hab[:5]: print(f"[cruce]    {_mask_value(n)}: API={da[n]} HTML={dh[n]}")
    print(f"[cruce] VEREDICTO: {'IDÉNTICOS — se puede migrar' if not (sa ^ sh) and not dif_hab else 'DIFIEREN — no migrar aún'}")


def pgo_explore(paths, date_str, dump=False, trace_net=False, introspect=False):
    """Abre sesión en PGO y perfila los reportes indicados. NO escribe nada."""
    _pgo_require()
    from playwright.sync_api import sync_playwright
    api_calls = []
    fecha = datetime.date.fromisoformat(date_str).strftime(PGO_DATE_FMT) if date_str else None
    launch_kw = {"headless": True}
    if os.environ.get("PGO_CHROMIUM"):
        launch_kw["executable_path"] = os.environ["PGO_CHROMIUM"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch_kw)
        page = browser.new_context(locale="es-CL").new_page()
        # La SPA pide sus datos por XHR. Si el reporte no renderiza tabla (el de
        # llegadas no la tiene), la API interna es la única vía razonable — y de
        # paso es más estable que pelear con un date-picker.
        if trace_net:
            pgo_api_probe(page, api_calls)
        base = PGO_BASE_URL
        try:
            page.goto(base + PGO_GEOS_PATH, wait_until="networkidle", timeout=60000)
        except Exception as e:
            if "ERR_NAME_NOT_RESOLVED" not in str(e):
                raise
            alt = (base.replace("://www.", "://", 1) if "://www." in base
                   else base.replace("://", "://www.", 1))
            print(f"[explore] {base} no resuelve; reintento con {alt}")
            page.goto(alt + PGO_GEOS_PATH, wait_until="networkidle", timeout=60000)
            base = alt
        globals()["PGO_BASE_URL"] = base
        if not _pgo_logged_in(page):
            _pgo_login(page)
            page.wait_for_load_state("networkidle", timeout=60000)
            for _ in range(40):
                page.wait_for_timeout(500)
                if _pgo_logged_in(page) or _pgo_error_msg(page):
                    break
            if not _pgo_logged_in(page):
                raise SystemExit("[explore] No pude iniciar sesión (ver §4.1: PGO_USER es el RUT).")
        # Sin esto todo reporte sale vacío: PGO abre en Torres del Paine.
        page.goto(PGO_BASE_URL + PGO_GEOS_PATH, wait_until="networkidle", timeout=60000)
        _pgo_set_destino(page, PGO_DESTINO)
        # La introspección va PRIMERO: si el esquema contesta, deja de tener
        # sentido adivinar selectores para los reportes que no renderizan.
        if introspect:
            pgo_resolve_hotel(page)
            pgo_introspect(page)
            pgo_introspect_types(page, PGO_TYPES_INTERES, max_depth=2)
            pgo_introspect_types(page, PGO_TYPES_GRANDES, max_depth=0,
                                 _filtro=_GQL_CAMPO_INTERES)
        # "inout" no es una página: es la query GraphQL de horas. Se prueba acá
        # antes de cablearla al sync productivo.
        if "inout" in paths:
            print(f"\n[explore] ===== inout (GraphQL reportInOut · hotelId={PGO_HOTEL_ID}) =====")
            horas, tot = pgo_fetch_inout(page, date_str or datetime.date.today().isoformat())
            print(f"[explore] totales: {tot}")
            con_in  = sum(1 for v in horas.values() if v.get("inAt"))
            con_out = sum(1 for v in horas.values() if v.get("outAt"))
            src = {}
            for v in horas.values():
                for k in ("inSrc", "outSrc"):
                    if v.get(k):
                        src[f"{k}={v[k]}"] = src.get(f"{k}={v[k]}", 0) + 1
            print(f"[explore] habs con hora de llegada: {con_in} · con hora de salida: {con_out}")
            print(f"[explore] origen del dato: {src or '(ninguno)'}")
            # Sólo el FORMATO de las horas, sin ligarlas a ninguna habitación.
            muestras = sorted({v[k] for v in horas.values() for k in ("inAt", "outAt") if v.get(k)})[:6]
            print(f"[explore] formato de las marcas: {muestras}")
            pgo_probe_arrival(page, date_str or datetime.date.today().isoformat())
            pgo_probe_roster(page, date_str or datetime.date.today().isoformat())
            try:
                _f = datetime.date.fromisoformat(date_str).strftime(PGO_DATE_FMT) if date_str else None
                _geos = _pgo_read_report(page, PGO_GEOS_PATH, _f)
                pgo_cruce_roster(page, date_str or datetime.date.today().isoformat(), _geos)
                _diet = _pgo_read_report(page, PGO_DIETAS_PATH, _f)
                pgo_probe_dietas(page, date_str or datetime.date.today().isoformat(), _diet)
                _iso = date_str or datetime.date.today().isoformat()
                pgo_compara_roster(pgo_fetch_roster(page, _iso)[0],
                                   parse_pgo(_geos, _diet, _iso))
            except Exception as e:
                print(f"[cruce] no pude comparar contra el HTML: {type(e).__name__}: {e}")

        # Tampoco es una página: sondea el esquema y la columna del Geos para
        # saber por dónde pedir las exploraciones antes de escribir el mapeo.
        if "exploraciones" in paths:
            pgo_probe_exploraciones(page, date_str or datetime.date.today().isoformat())
        if "crs" in paths:
            pgo_probe_crs(page, date_str or datetime.date.today().isoformat())
        if "llegadas" in paths:
            pgo_probe_llegadas(page, date_str or ahora_chile().date().isoformat())

        for nombre, path in paths.items():
            if nombre in ("inout", "exploraciones", "crs", "llegadas"):
                continue
            print(f"\n[explore] ===== {nombre}  ({path}) =====")
            try:
                rows = _pgo_read_report(page, path, fecha,
                                        f"explore-{nombre}" if dump else None,
                                        kind=nombre, date_iso=date_str)
                _pgo_profile(nombre, rows)
            except SystemExit as e:
                # Un reporte que no se deja leer no debe abortar los demás: el
                # mapa de estructura ya quedó impreso por _pgo_read_report.
                print(f"[explore] {nombre}: no pude extraer la grilla. {e}")
            except Exception as e:
                print(f"[explore] {nombre}: error inesperado: {type(e).__name__}: {e}")
        browser.close()
    if trace_net and api_calls:
        print(f"\n[explore] === API de PGO: {len(api_calls)} llamadas ===")
        for i, c in enumerate(api_calls, 1):
            print(f"\n[explore] --- #{i} desde '{c['pagina']}' · {c['metodo']} {c['status']} {c['url']}")
            print(f"[explore] request: {c['req']}")
            print("[explore] respuesta (esqueleto, sin valores):")
            for ln in str(c["shape"]).splitlines()[:40]:
                print(f"[explore]   {ln}")


def pgo_fetch(date_str, dump=False, trace_net=False):
    """Login en PGO + lectura de Geos y Dietas del día → (geos_rows, dietas_rows)."""
    _pgo_require()
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise SystemExit(
            "[sync-viajeros] Falta Playwright. Instalá:\n"
            "  pip install playwright && python -m playwright install chromium\n"
            "  (en el workflow ya se instala automáticamente)."
        )
    # date_str None = respetar la fecha que PGO trae por defecto (el día
    # operativo, que es el siguiente). Sólo se fuerza si el owner pidió --date.
    fecha = datetime.date.fromisoformat(date_str).strftime(PGO_DATE_FMT) if date_str else None
    api_calls = []
    llegadas = []
    # PGO_CHROMIUM: ruta a un Chromium ya instalado. Útil en runners self-hosted
    # (o si PGO resulta accesible sólo desde la red corporativa) para no bajar
    # navegadores. Vacío = Playwright usa el suyo.
    launch_kw = {"headless": True}
    if os.environ.get("PGO_CHROMIUM"):
        launch_kw["executable_path"] = os.environ["PGO_CHROMIUM"]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch_kw)
        ctx = browser.new_context(locale="es-CL")
        page = ctx.new_page()

        # Diagnóstico opcional: registra las llamadas XHR/fetch de la SPA. Sirve
        # para descubrir la API interna y, más adelante, pedir el JSON directo
        # (sin navegador) — mucho más rápido y estable que leer el HTML.
        if trace_net:
            def _on_resp(resp):
                try:
                    if resp.request.resource_type in ("xhr", "fetch"):
                        api_calls.append(f"{resp.request.method} {resp.status} {resp.url}")
                except Exception:
                    pass
            page.on("response", _on_resp)

        # 1) Sesión. Muchas apps redirigen al login al entrar a una ruta privada.
        #    Si el host no resuelve, probamos la variante con/sin "www." — los
        #    navegadores esconden el "www." en la barra, así que la URL que uno
        #    copia a mano suele venir sin él aunque el DNS sólo tenga el www.
        base = PGO_BASE_URL
        try:
            page.goto(base + PGO_GEOS_PATH, wait_until="networkidle", timeout=60000)
        except Exception as e:
            if "ERR_NAME_NOT_RESOLVED" not in str(e):
                raise
            alt = (base.replace("://www.", "://", 1) if "://www." in base
                   else base.replace("://", "://www.", 1))
            print(f"[sync-viajeros] {base} no resuelve; reintento con {alt}")
            page.goto(alt + PGO_GEOS_PATH, wait_until="networkidle", timeout=60000)
            base = alt
        globals()["PGO_BASE_URL"] = base   # las lecturas siguientes usan el host que sí funcionó
        if not _pgo_logged_in(page):
            if dump:
                _pgo_dump(page, "login")
            _pgo_form_report(page, "formulario de acceso (antes de completar)")
            _pgo_login(page)
            page.wait_for_load_state("networkidle", timeout=60000)
            # Esperar POR CONDICIÓN, no por tiempo fijo: PGO tarda distinto en
            # cada intento (con 1,5 s fijos el login entraba unas veces sí y
            # otras no). Se sondea hasta 20 s: corta apenas desaparece el
            # formulario o aparece un mensaje de error.
            for _ in range(40):
                page.wait_for_timeout(500)
                if _pgo_logged_in(page) or _pgo_error_msg(page):
                    break
            if not _pgo_logged_in(page):
                _pgo_form_report(page, "formulario tras intentar entrar")
                msg = _pgo_error_msg(page)
                raise SystemExit(
                    "[sync-viajeros] No pude iniciar sesión en PGO (sigue apareciendo el "
                    "formulario)."
                    + (f"\n  PGO dice: “{msg}”" if msg else "")
                    + "\n  Ojo: el campo de acceso de PGO es el RUT, no un nombre de usuario"
                      " — el secret PGO_USER debe llevar el RUT tal como se escribe al entrar"
                      " a mano.\n  Si el mensaje de arriba no aclara, corré con dump_html."
                )
            print("[sync-viajeros] Sesión iniciada en PGO.")
        else:
            print("[sync-viajeros] Sesión activa (sin formulario de login).")

        # 2) Destino: PGO abre en Torres del Paine. Se cambia ya parado en la
        # página del reporte — recién ahí está montada la cabecera con el menú
        # (justo después del login la SPA todavía no la dibujó).
        page.goto(PGO_BASE_URL + PGO_GEOS_PATH, wait_until="networkidle", timeout=60000)
        destino_ok = _pgo_set_destino(page, PGO_DESTINO)
        # Antes de leer nada: ¿la cuenta puede ver Atacama? (ver la función)
        hotel_ok = _pgo_verificar_hotel(page, date_str or datetime.date.today().isoformat())

        # 3) Reportes del día
        # El roster sale de la API desde el 2026-08-17: verificado contra el HTML
        # campo por campo, 0 diferencias en los 7 campos sobre 70 filas (§4.2).
        # El scraping de Geos queda como RESPALDO automático: si la query falla,
        # el sync no se cae — vuelve a leer la tabla. Es el corazón del módulo,
        # así que conserva las dos vías.
        fecha_iso = date_str or _pgo_fecha_visible(page)
        geos = []
        roster_api, nacnames, crs = None, {}, {}
        try:
            roster_api, nacnames, crs = pgo_fetch_roster(
                page, fecha_iso or datetime.date.today().isoformat())
            if not roster_api:
                raise ValueError("la API devolvió 0 viajeros")
        except Exception as e:
            print(f"[sync-viajeros] roster por API falló ({type(e).__name__}: {e}); "
                  "vuelvo al Reporte Geos por HTML.")
            roster_api, nacnames, crs = None, {}, {}
            # El respaldo HTML lee el destino ACTIVO de la sesión, sin forma de
            # cruzarlo contra la API. Sólo vale si el hotel quedó confirmado:
            # acceso por API + (destino elegido, o cuenta de un solo hotel).
            if not hotel_ok or destino_ok is False:
                raise SystemExit(
                    "[sync-viajeros] ⚠ Sin roster por API y sin confirmar que las páginas "
                    f"muestren {PGO_DESTINO} (acceso={hotel_ok}, destino={destino_ok}).\n"
                    "  No escribo nada: el respaldo HTML podría ser de otro lodge.")
        # Llegadas de MAÑANA para el rotulador de pasaportes (una consulta más,
        # la misma query). Si falla, el sync sigue: es un extra, no el roster.
        llegadas = []
        if roster_api:
            try:
                man_iso = (datetime.date.fromisoformat(fecha_iso or datetime.date.today().isoformat())
                           + datetime.timedelta(days=1)).isoformat()
                llegadas = pgo_fetch_llegadas(page, man_iso, set(crs.values()))
            except Exception as e:
                print(f"[sync-viajeros] Aviso: sin llegadas de mañana ({type(e).__name__}: {e})")
                llegadas = []
        # El Geos se lee SIEMPRE desde el 2026-09-16, no sólo como respaldo: sus
        # columnas `exp` e `historia` son la exploración del día y el histórico
        # del viajero, y no existen en ninguna otra fuente que hoy consultemos
        # (la API las tiene, pero atadas por travellersIds, que no guardamos).
        # Cuesta una navegación más por corrida; es el precio acordado.
        #
        # Que falle NO debe tumbar el sync cuando el roster ya vino por API: se
        # pierden exp/historia y el resto sigue igual. Si el roster NO vino, en
        # cambio, el Geos es el corazón y su SystemExit tiene que propagar.
        if roster_api is None:
            geos = _pgo_read_report(page, PGO_GEOS_PATH, fecha, "geos" if dump else None)
        else:
            try:
                geos = _pgo_read_report(page, PGO_GEOS_PATH, fecha, "geos" if dump else None)
            except Exception as e:
                print(f"[sync-viajeros] Aviso: sin exploraciones — no pude leer el "
                      f"Reporte Geos ({type(e).__name__}: {e})")
                geos = []
        _pgo_verificar_mismo_hotel(roster_api, geos)
        dietas = _pgo_read_report(page, PGO_DIETAS_PATH, fecha, "dietas" if dump else None)
        # Horas reales de movimiento por GraphQL (enfoque híbrido: el roster
        # sigue saliendo del HTML, que funciona; esto es lo nuevo). Si falla,
        # devuelve vacío y el sync continúa sin horas en vez de caerse.
        try:
            horas, totales = pgo_fetch_inout(page, fecha_iso or datetime.date.today().isoformat())
        except Exception as e:
            print(f"[sync-viajeros] Aviso: sin horas de movimiento ({type(e).__name__}: {e})")
            horas, totales = {}, {}
        # Comedor: cubiertos por servicio segun PGO. Es una SEGUNDA opinion
        # frente al conteo por presencia que hace la app; si divergen, algo se
        # perdio en el cruce. Que falle no debe tumbar el sync.
        try:
            # Foto de la tabla del pie ANTES de tocar la fecha: el reporte abre
            # en la fecha por defecto de PGO (mañana). Sirve de testigo — si
            # después de fijar la fecha la tabla es idéntica, el REFRESCAR no
            # surtió efecto y se estaría leyendo el día por defecto.
            page.goto(PGO_BASE_URL + PGO_COMEDOR_PATH, wait_until="networkidle", timeout=60000)
            res_defecto = _pgo_comedor_resumen(page)
            filas_com = _pgo_read_report(page, PGO_COMEDOR_PATH, fecha,
                                         "comedor" if dump else None)
            filas_res = _pgo_comedor_resumen(page)
            fecha_contenido_ok = not (fecha and res_defecto and filas_res == res_defecto)
            if not fecha_contenido_ok:
                # Segundo intento: click despachado desde el DOM, que sí llega
                # al elemento clickeable y no a un <span> interior.
                print("[sync-viajeros] comedor: la tabla no cambió al fijar la fecha; "
                      "reintento con el calendario y el REFRESCAR desde el DOM.")
                _pgo_forzar_fecha(page, fecha)      # calendario + eventos de Vue
                page.wait_for_timeout(800)
                _pgo_refrescar_js(page)             # click sobre el ancestro clickeable
                page.wait_for_load_state("networkidle", timeout=60000)
                page.wait_for_timeout(1500)
                filas_res = _pgo_comedor_resumen(page)
                fecha_contenido_ok = filas_res != res_defecto
                if fecha_contenido_ok:
                    filas_com = _pgo_extraer_tabla(page)
                    print(f"[sync-viajeros] comedor: recargado, {len(filas_com)} filas.")
                    print(f"[sync-viajeros] tabla Hoy/Mañana tras el reintento: {filas_res}")
            if not fecha_contenido_ok:
                # La grilla sigue en el día por defecto: mejor sin comedor que
                # con los cubiertos del día equivocado.
                print("[sync-viajeros] comedor DESCARTADO: la grilla quedó en la fecha "
                      "por defecto de PGO pese a fijar la fecha.")
                comedor = None
            elif not getattr(_pgo_read_report, "ultima_fecha_ok", True):
                # Mejor sin comedor que con el comedor de MAÑANA: los cubiertos
                # del día equivocado se verían perfectamente normales.
                print("[sync-viajeros] comedor DESCARTADO: no se pudo confirmar la fecha.")
                comedor = None
            else:
                comedor = parse_comedor(filas_com)
                # La tabla del pie son 7 filas de etiqueta + números: se vuelca
                # entera al log. Sin esto, leer la columna equivocada se ve
                # exactamente igual que leer la correcta.
                print(f"[sync-viajeros] tabla Hoy/Mañana cruda: {filas_res}")
                hoy_tot, man_tot = parse_comedor_resumen(filas_res)
                sumas = comedor.pop("totales")          # suma del detalle por grupo
                comedor["diaGrupos"] = "hoy"
                if hoy_tot:
                    comedor["totales"] = hoy_tot
                    comedor["totalesManana"] = man_tot
                    print(f"[sync-viajeros] comedor HOY: {hoy_tot}")
                    # El detalle por grupo y la columna Hoy describen el MISMO
                    # día: si no cuadran, uno de los dos no es el día pedido.
                    if any(sumas.get(k) != hoy_tot.get(k) for k in ("almuerzos", "cena")):
                        comedor["diaGrupos"] = "?"
                        print(f"[sync-viajeros] ⚠ el detalle por grupo ({sumas}) no cuadra "
                              f"con la columna Hoy: el detalle puede ser de otro día.")
                else:
                    # Sin cubiertos es mejor que con los del día equivocado:
                    # la app no dibuja el chip "comen" si no hay totales.
                    comedor["totalesManana"] = sumas
                    print("[sync-viajeros] Aviso: no encontré la tabla Hoy/Mañana — sin cubiertos.")
                print(f"[sync-viajeros] comedor: {len(comedor['grupos'])} grupos · "
                      f"detalle={comedor['diaGrupos']} · suma del detalle {sumas}")
        except Exception as e:
            print(f"[sync-viajeros] Aviso: sin reporte de comedor ({type(e).__name__}: {e})")
            comedor = None
        # Cumpleaños del mes. Que falle no debe tumbar el sync.
        try:
            cumples = parse_birthday(_pgo_read_report(
                page, PGO_BIRTHDAY_PATH, fecha, "cumples" if dump else None,
                kind="birthday", date_iso=fecha_iso))
            print(f"[sync-viajeros] cumpleaños del mes: {len(cumples)}")
        except Exception as e:
            print(f"[sync-viajeros] Aviso: sin reporte de cumpleaños ({type(e).__name__}: {e})")
            cumples = {}
        # RDE: hora de salida de la exploración AM, para el rush del desayuno.
        rde = _pgo_rde_leer(page, fecha, fecha_iso, "rde" if dump else None)
        # Y el de MAÑANA, en las corridas de la tarde-noche: la app muestra el
        # rush del día siguiente desde las 22:00 (decisión del owner,
        # 2026-10-29), cuando el doc todavía es de hoy. Va con el checkout de
        # mañana, que el reportInOut de hoy no trae.
        manana = None
        dia = datetime.date.fromisoformat(fecha_iso or datetime.date.today().isoformat())
        if _leer_rde_manana(dia):
            m = dia + datetime.timedelta(days=1)
            rde_m = _pgo_rde_leer(page, m.strftime(PGO_DATE_FMT), m.isoformat(),
                                  "rde-manana" if dump else None)
            if rde_m:
                try:
                    horas_m, _ = pgo_fetch_inout(page, m.isoformat())
                except Exception as e:
                    print(f"[sync-viajeros] Aviso: sin checkout de mañana ({type(e).__name__}: {e})")
                    horas_m = {}
                manana = {"date": m.isoformat(), "rde": rde_m, "horas": horas_m}
        browser.close()

    if trace_net and api_calls:
        print("[sync-viajeros] Llamadas XHR/fetch detectadas (candidatas a API directa):")
        for c in dict.fromkeys(api_calls):
            print("   ", c)
    return (geos, dietas, (fecha_iso or datetime.date.today().isoformat()),
            horas, totales, comedor, cumples, roster_api, nacnames, rde, manana, crs, llegadas)


# Mapeo encabezado de PGO (ya normalizado) → campo interno. Varios alias por si
# PGO nombra distinto que el PDF. Ajustar contra el HTML si algún nombre difiere.
PGO_GEOS_COLS = {
    "hab": "hab", "habitacion": "hab",
    "viajero": "nombre", "nombre": "nombre",
    "nac": "nac", "nacionalidad": "nac",
    "in/out": "inout", "inout": "inout", "in / out": "inout",
    "edad": "edad", "grupo": "grupo",
    # El Geos trae su propio comentario por viajero. Cubre a TODOS los in-house,
    # mientras que Dietas parece listar sólo el movimiento del día — por eso se
    # usa como segunda fuente de observaciones (ver parse_pgo).
    "comentario geos": "obs_geos", "comentario": "obs_geos",
    # Descubiertas con --explore el 2026-09-15. No estaban documentadas en
    # ninguna parte del repo y son las dos que el salón pedía: `exp` es la
    # exploración de HOY con su turno, `historia` lo que el viajero YA hizo.
    "exp": "exp", "exploracion": "exp", "excursion": "exp",
    "historia": "historia", "historial": "historia",
}
PGO_DIET_COLS = {
    "hab": "hab", "nombre": "nombre", "viajero": "nombre",
    "edad": "edad", "nac": "nac", "grupo": "grupo",
    "observaciones": "obs", "observacion": "obs", "observaciones geos": "obs",
}


def _remap(row, colmap):
    return {colmap[k]: v for k, v in row.items() if k in colmap}


def _to_int(s, default=0):
    m = re.search(r"\d+", str(s or ""))
    return int(m.group()) if m else default


def _pgo_inout(val, year):
    """'20-07 22-07' (con saltos u otros separadores) -> ('YYYY-07-20','YYYY-07-22').

    El reporte no trae el año. Si el OUT cae antes que el IN, la estadía cruza
    el año nuevo (p.ej. 30-12 → 02-01) y el OUT se corre al año siguiente.
    """
    ds = re.findall(r"(\d{1,2})[-/](\d{1,2})", str(val or ""))
    def iso(dd, mm, y=year):
        return f"{y:04d}-{int(mm):02d}-{int(dd):02d}"
    if len(ds) >= 2:
        ind, outd = iso(*ds[0]), iso(*ds[1])
        if outd < ind:                       # cruce de año (dic → ene)
            outd = iso(ds[1][0], ds[1][1], year + 1)
        return ind, outd
    if len(ds) == 1:
        return iso(*ds[0]), ""
    return "", ""


# ── Observaciones por persona del reporte de comedor ─────────────────────────
# El comedor trae, por grupo, un texto con las restricciones de CADA integrante:
#   "(Elana) - Observaciones: NO CERDO (Ari Caleb) - ALERGIA a maní, no cerdo."
# Hasta el 2026-08-17 ese texto se guardaba entero en el grupo y NUNCA pasaba
# por obs_to_tags: la alergia al maní de Ari Caleb no generaba chip en ninguna
# parte. Es una tercera fuente de restricciones, además de Dietas y del
# comentario del Geos, y perderla es exactamente lo que no puede pasar.
_OBS_PERSONA = re.compile(r"\(([^)]{2,60})\)\s*[-–:]?\s*")


def parse_obs_comedor(texto):
    """'(A) - obs (B) - obs' → [(nombre, observación), …].

    Se parte por los paréntesis, que es lo único estable del formato: el resto
    del texto varía entre 'Observaciones:', 'Restricciones almientarias:' (sic,
    con la errata de PGO) y texto suelto.
    """
    t = fix_mojibake(texto or "").strip()
    if not t:
        return []
    partes = _OBS_PERSONA.split(t)
    # split con un grupo de captura deja [previo, nombre1, obs1, nombre2, obs2…]
    out = []
    for i in range(1, len(partes) - 1, 2):
        nombre = partes[i].strip()
        obs = (partes[i + 1] or "").strip(" -–:;.")
        if nombre and obs:
            out.append((nombre, obs))
    return out


def _nombre_calza(corto, completo):
    """¿'Ari Caleb' identifica a 'Ari Caleb Rosenberg'? Todas las palabras del
    nombre corto tienen que estar en el completo. Evita que 'Ana' matchee con
    cualquiera que tenga esa sílaba suelta."""
    a = set(norm_key(corto).split())
    b = set(norm_key(completo).split())
    return bool(a) and a.issubset(b)


def cruzar_obs_comedor(rows, comedor, date_str=None):
    """Suma al `obs` de cada viajero lo que el comedor dice de él.

    El cruce va POR HABITACIÓN primero y por nombre después: el comedor sólo da
    el nombre de pila, y buscarlo contra los 70 del roster invita a un falso
    positivo. Acotado a las habs del grupo, el riesgo desaparece.
    UNIÓN, nunca reemplazo: lo del comedor se agrega a lo que ya había.

    OJO CON EL DÍA: el detalle por grupo del comedor describe MAÑANA, y sus
    habitaciones son las de mañana. Una restricción es de la persona y no del
    día, así que sigue sirviendo — pero SÓLO para quien también está mañana.
    A quien se va hoy ese reporte no lo describe, y su habitación puede
    amanecer ocupada por otro: como el comedor sólo da el nombre de pila, ahí
    es exactamente donde nacería el falso positivo que pega una alergia ajena
    en el plato equivocado. Por eso los salientes de hoy quedan fuera.
    """
    if not comedor or not comedor.get("grupos"):
        return rows, 0
    sumadas, saltadas = 0, 0
    idx = {}
    for i, r in enumerate(rows):
        idx.setdefault(str(r[0]), []).append(i)
    rows = [list(r) for r in rows]
    for g in comedor["grupos"]:
        for nombre, obs in parse_obs_comedor(g.get("obs")):
            # candidatos: sólo los viajeros de las habitaciones de ESE grupo
            cand = [i for h in (g.get("habs") or []) for i in idx.get(str(h), [])]
            for i in cand:
                if date_str and rows[i][6] == date_str:
                    # Se va hoy: mañana esa hab puede ser de otra persona.
                    saltadas += 1
                    continue
                if not _nombre_calza(nombre, rows[i][1]):
                    continue
                actual = rows[i][7] or ""
                if norm_key(obs) and norm_key(obs) not in norm_key(actual):
                    rows[i][7] = f"{actual} · {obs}".strip(" ·")
                    sumadas += 1
                break
    if saltadas:
        print(f"[sync-viajeros] comedor → obs: {saltadas} candidatos salteados "
              "(se van hoy; el detalle del comedor es de mañana)")
    return [tuple(r) for r in rows], sumadas


# ── Exploraciones (columnas `exp` e `historia` del Reporte Geos) ─────────────
# Formatos observados el 2026-09-15 sobre 100 filas reales:
#   exp       "AM Valle de la Luna"          77/100 con dato · 65 con AM/PM
#   historia  "El Valle Salado-2 (PM 12-09)" 75/100 con dato · 75 con AM/PM
#
# Los parsers son DEFENSIVOS a propósito: el texto crudo se guarda siempre, y
# lo parseado se suma al lado. Un formato que no calce degrada a mostrar el
# crudo, nunca a mostrar nada — es el mismo criterio que `revisar` con las
# observaciones de dieta. Estos formatos se dedujeron de muestras ENMASCARADAS
# (el sondeo oculta los nombres propios), así que conviene desconfiar de ellos.
# Códigos de turno de PGO. Confirmados contra pantalla el 2026-09-16: un mismo
# viajero puede tener AM, PM y NOC el mismo día, y el reporte los concatena.
# Agregar uno acá es todo lo que hace falta si aparece otro.
_TURNOS = ("FULL", "NOC", "AM", "PM")     # FULL primero: nunca es prefijo de otro
# Las exploraciones vienen PEGADAS, sin separador: "AM HK HuayraPM eBK Ckuta".
# PGO pone cada una en su propio elemento y textContent las une sin espacio.
# Por eso el corte es un lookahead — parte ANTES del código aunque venga
# soldado a la letra anterior — y exige espacio o fin después, para no cortar
# un nombre que por casualidad termine en esas letras.
_RX_EXP_CORTE = re.compile(r"(?=(?:%s)(?:\s|$))" % "|".join(_TURNOS))
_RX_EXP_TURNO = re.compile(r"^(%s)(?:\s|$)" % "|".join(_TURNOS))
# Cada entrada del histórico termina en "(TURNO DD-MM)". El nombre es todo lo
# que va antes, sin comerse el paréntesis anterior: por eso el no-codicioso.
# Los turnos son los mismos de _TURNOS. Hasta el 2026-09-30 esta regex decía
# sólo AM|PM y las entradas NOC y FULL se perdían SIN aviso: como algo del
# histórico sí parseaba, tampoco caía a historiaTxt. Al viajero de la hab 44
# le quedaban 2 de 5 exploraciones, y se le borraba justo la Astronomía.
_RX_HIST_ITEM = re.compile(r"([^()]+?)\s*\(\s*(%s)\s+(\d{1,2}-\d{1,2})\s*\)" % "|".join(_TURNOS), re.I)


def parse_exp(texto):
    """La columna `exp` → LISTA de exploraciones del día.

    'AM HK HuayraPM eBK CkutaNOC Astronomia'
      → [{'t':'AM','n':'HK Huayra'}, {'t':'PM','n':'eBK Ckuta'}, {'t':'NOC','n':'Astronomia'}]

    Un viajero puede tener varias en el mismo día. La primera versión (2026-09-16)
    asumía UNA sola y devolvía {'txt','turno'}: sacaba el 'AM' inicial y metía
    todo el resto —códigos de turno incluidos— como si fuera el nombre. En
    pantalla eso se veía como 'AM HK HuayraPM eBK CkutaNOC Astronomia' con un
    solo código resaltado. Lo reportó el owner desde el iPhone.

    Sin código de turno reconocible, la entrada igual se devuelve con 'n' y sin
    't': se muestra como texto y no se pierde.
    """
    t = fix_mojibake(texto or "").strip()
    if not t:
        return None
    out = []
    for parte in _RX_EXP_CORTE.split(t):
        parte = parte.strip(" ·,;-")
        if not parte:
            continue
        m = _RX_EXP_TURNO.match(parte)
        item = {}
        if m:
            item["t"] = m.group(1).upper()
            parte = parte[m.end():].strip(" ·,;-")
        if parte:
            item["n"] = parte
        if item:
            out.append(item)
    return out or None


def parse_historia(texto):
    """'El Valle Salado-2 (PM 12-09)' → [{'n':…, 't':'PM', 'd':'12-09'}, …].

    Devuelve (lista, crudo). La lista puede venir vacía con crudo no vacío: ahí
    el formato cambió y la app muestra el texto tal cual en vez de nada.
    """
    t = fix_mojibake(texto or "").strip()
    if not t:
        return [], ""
    items = []
    for nombre, turno, fecha in _RX_HIST_ITEM.findall(t):
        n = nombre.strip(" ·,;-")
        if n:
            items.append({"n": n, "t": turno.upper(), "d": fecha})
    return items, t


def exploraciones_por_nombre(geos_rows):
    """Filas del Geos → {nombre_normalizado: {'exp':…, 'historia':…, 'historiaTxt':…}}.

    Se cruza por NOMBRE porque es lo único que comparten el Geos y el roster de
    la API. Por habitación sería un error conocido: una hab que se reocupa el
    mismo día le pegaría las exploraciones del que se fue al que llega.
    """
    out = {}
    for raw in geos_rows or []:
        r = _remap(raw, PGO_GEOS_COLS)
        nombre = (r.get("nombre") or "").strip()
        if not nombre:
            continue
        datos = {}
        exp = parse_exp(r.get("exp"))
        if exp:
            datos["exp"] = exp
        hist, crudo = parse_historia(r.get("historia"))
        if hist:
            datos["historia"] = hist
        elif crudo:
            datos["historiaTxt"] = crudo      # formato inesperado: no se pierde
        if datos:
            out[norm_key(fix_mojibake(nombre))] = datos
    con_exp  = sum(1 for d in out.values() if d.get("exp"))
    con_hist = sum(1 for d in out.values() if d.get("historia") or d.get("historiaTxt"))
    sin_parse = sum(1 for d in out.values() if d.get("historiaTxt"))
    print(f"[sync-viajeros] exploraciones: {con_exp} con exploración del día · "
          f"{con_hist} con histórico"
          + (f" · ⚠ {sin_parse} histórico sin parsear (se muestra crudo)" if sin_parse else ""))
    return out


# ── Reporte diario de exploración (RDE) ──────────────────────────────────────
# Columnas: Hab · Nombre · AM · Exploración · PM · Exploración. AM y PM son la
# HORA de salida ('08:00') y "-" cuando no hay. Visto el 2026-10-28 sobre 85
# filas reales. Es el único reporte que da la hora de salida POR VIAJERO: la
# columna `exp` del Geos trae el turno, no la hora.
#
# Alimenta el rush del desayuno (decisión del owner, 2026-10-28): cuántos pasan
# a desayunar en cada rango según a qué hora tienen que estar fuera del hotel.
# El conteo lo hace la app, que además cruza con la hora de checkout (outAt).
#
# Ojo: el RDE trae sólo el PRIMER nombre ("Maria Ignacia", "Rene"). Por eso el
# cruce es por habitación + comienzo del nombre, y nunca por nombre a secas.
_RX_HORA = re.compile(r"\b(\d{1,2}):(\d{2})\b")


def _hab_rde(v):
    """'2' / '02' / 'Hab 02' → '02', igual que el roster de la API."""
    s = str(v or "").strip()
    d = re.sub(r"\D", "", s)
    return d.zfill(2) if d else s


def parse_rde(rows, fecha_iso=None):
    """Filas del RDE → {hab: [(nombre_normalizado, {'h':'08:00', 'n':'HOTEL AM'})]}.

    Sólo entran las filas con hora AM. Las sin hora ("-") no salen en la mañana
    y no aportan al rush.
    """
    out, n = {}, 0
    for r in rows or []:
        nombre = (r.get("nombre") or "").strip()
        m = _RX_HORA.search(str(r.get("am") or ""))
        if not nombre or not m:
            continue
        datos = {"h": f"{int(m.group(1)):02d}:{m.group(2)}"}
        exp = (r.get("exploracion") or "").strip(" -")
        if exp:
            datos["n"] = exp
        out.setdefault(_hab_rde(r.get("hab")), []).append((norm_key(nombre), datos))
        n += 1
    hotel = sum(1 for l in out.values() for _, d in l if es_hotel_am(d.get("n")))
    print(f"[sync-viajeros] RDE{' ' + fecha_iso if fecha_iso else ''}: {len(rows or [])} filas · {n} con hora AM · {hotel} HOTEL AM")
    return out


def _pgo_rde_esperar(page, filas, tope_s=30, quieto_s=4):
    """Relee el RDE hasta que la tabla deja de cambiar.

    El 2026-10-28 el sync (y AUTOPRINT) leyeron 10 filas sin ninguna hora,
    mientras la misma página abierta a mano mostraba 85 con hora. Los lectores
    cortan apenas aparece la primera fila, y la sospecha es que el RDE arma la
    tabla en etapas. Acá se espera a que quede QUIETA `quieto_s` segundos
    (hasta `tope_s`), y se deja en el log cómo evolucionó.
    """
    def firma(fs):
        return (len(fs), sum(1 for r in fs if _RX_HORA.search(str(r.get("am") or ""))))
    ultima, quieto, evol = firma(filas), 0, [firma(filas)]
    for _ in range(tope_s):
        page.wait_for_timeout(1000)
        nuevas = _pgo_extraer_tabla(page, dup=True) or filas
        f = firma(nuevas)
        if f != ultima:
            ultima, quieto, filas = f, 0, nuevas
            evol.append(f)
        else:
            filas = nuevas
            quieto += 1
            if quieto >= quieto_s and f[1]:
                break
    print("[sync-viajeros] RDE (filas, con hora): " + " → ".join(f"{n}/{h}" for n, h in evol))
    return filas


def _pgo_rde_switch(page, fecha_iso, filas):
    """Plan B: el RDE tiene un interruptor junto a la fecha (`.switch-date`).

    Si esperar no trajo ninguna hora, se prueba con el interruptor + Refrescar.
    El resultado sólo se acepta si el título sigue diciendo la fecha pedida
    ("Reporte diario de exploración (2026-10-28)"): un interruptor que cambie
    el día daría horas de otro día con aspecto perfectamente normal.
    """
    try:
        sw = page.query_selector(".switch-date")
        if not sw:
            print("[sync-viajeros] RDE: sin interruptor de fecha que probar.")
            return filas
        antes = sw.get_attribute("class") or ""
        sw.click()
        page.wait_for_timeout(800)
        _pgo_click_text(page, "refrescar")
        page.wait_for_load_state("networkidle", timeout=60000)
        nuevas = _pgo_rde_esperar(page, _pgo_extraer_tabla(page, dup=True) or [])
        titulo = page.evaluate(
            "() => (document.querySelector('.page-title') || {}).innerText || ''")
        print(f"[sync-viajeros] RDE plan B: interruptor {'is-checked' in antes}→"
              f"{'is-checked' in (sw.get_attribute('class') or '')} · título «{titulo.strip()}»")
        if fecha_iso and fecha_iso in titulo and nuevas:
            return nuevas
        print("[sync-viajeros] RDE plan B descartado (título sin la fecha pedida o sin filas).")
    except Exception as e:
        print(f"[sync-viajeros] RDE plan B falló ({type(e).__name__}: {e})")
    return filas


def _pgo_rde_leer(page, fecha, fecha_iso, dump_name=None):
    """RDE de una fecha → parse_rde(…), o {} si no se pudo leer o confirmar.

    Que falle no debe tumbar el sync: la app simplemente no dibuja el rush.
    """
    try:
        filas = _pgo_read_report(page, PGO_RDE_PATH, fecha, dump_name, dup=True)
        fecha_ok = getattr(_pgo_read_report, "ultima_fecha_ok", True)
        filas = _pgo_rde_esperar(page, filas)
        if not any(_RX_HORA.search(str(r.get("am") or "")) for r in filas):
            filas = _pgo_rde_switch(page, fecha_iso, filas)
        if dump_name:
            _pgo_dump(page, dump_name + "-final")
        if not fecha_ok:
            # Mismo criterio que el comedor: las horas de otro día se verían
            # perfectamente normales en el banner.
            print(f"[sync-viajeros] RDE {fecha_iso} DESCARTADO: no se pudo confirmar la fecha.")
            return {}
        return parse_rde(filas, fecha_iso)
    except Exception as e:
        print(f"[sync-viajeros] Aviso: sin RDE {fecha_iso} ({type(e).__name__}: {e})")
        return {}


# Desde qué hora de Chile se lee también el RDE de mañana. Cubre las corridas
# de 18, 20 y 22 (verano) o 19 y 21 (invierno) — las habituales, sin agregar
# ninguna: el rush nocturno se refresca con cada una.
RDE_MANANA_DESDE = 18


def _leer_rde_manana(dia):
    """¿Corresponde leer el RDE de dia+1? De tarde-noche, o si se está
    corriendo un día que en Chile ya pasó (a mano, de madrugada)."""
    try:
        from zoneinfo import ZoneInfo
        ahora = datetime.datetime.now(ZoneInfo("America/Santiago"))
    except Exception:
        ahora = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3)))
    return ahora.hour >= RDE_MANANA_DESDE or ahora.date() > dia


def es_hotel_am(exp):
    """'HOTEL AM' no es una salida: se queda en el lodge (cuenta aparte)."""
    return norm_key(exp or "") == "hotel am"


def rde_de(rde, hab, nombre):
    """La fila del RDE de este viajero, o None.

    'Maria Ignacia' calza con 'Maria Ignacia Sotomayor' de la misma hab. Si dos
    viajeros de la hab calzan con la misma fila (dos 'Maria …'), no se adivina:
    se devuelve None y build_doc avisa.
    """
    k = norm_key(nombre)
    cands = [d for pre, d in (rde or {}).get(hab, [])
             if pre and (k == pre or k.startswith(pre + " "))]
    return cands[0] if len(cands) == 1 else None


def parse_roster_con_dietas(roster_rows, dietas_rows):
    """Roster de la API + observaciones del reporte de Dietas, cruzadas por nombre.

    El roster ya viene en el formato final; lo único que falta es pegarle la
    observación, que sigue saliendo del HTML porque ahí hay más señal.
    """
    diet = {}
    for r in (_remap(x, PGO_DIET_COLS) for x in dietas_rows):
        if r.get("nombre"):
            diet[norm_key(r["nombre"])] = (r.get("obs") or "").strip()
    out, con_obs = [], 0
    for hab, nombre, edad, nac, grupo, ind, outd, _ in roster_rows:
        obs = diet.get(norm_key(nombre), "")
        if obs:
            con_obs += 1
        out.append((hab, nombre, edad, nac, grupo, ind, outd, obs))
    print(f"[sync-viajeros] cruce dietas→roster: {con_obs} de {len(dietas_rows)} observaciones pegadas")
    return out


def parse_pgo(geos_rows, dietas_rows, date_str):
    """
    Cruza Geos+Dietas (dicts leídos de PGO) -> filas en el MISMO formato que
    SEED_ROWS (hab, nombre, edad, nac, grupo, in, out, obs). De ahí en adelante
    build_doc() y obs_to_tags() hacen el resto sin cambios.

    Roster desde Geos (manda hab/edad/nac/grupo/IN-OUT); observación de dieta
    cruzada por norm_key(nombre) desde Dietas y pegada verbatim en obs.
    """
    year = datetime.date.fromisoformat(date_str).year
    diet = {}
    for r in (_remap(x, PGO_DIET_COLS) for x in dietas_rows):
        if r.get("nombre"):
            diet[norm_key(r["nombre"])] = (r.get("obs") or "").strip()
    rows = []
    for r in (_remap(x, PGO_GEOS_COLS) for x in geos_rows):
        nombre = (r.get("nombre") or "").strip()
        if not nombre:
            continue
        hab_digits = re.sub(r"\D", "", str(r.get("hab") or ""))
        hab = hab_digits.zfill(2) if hab_digits else str(r.get("hab") or "").strip()
        ind, outd = _pgo_inout(r.get("inout"), year)
        obs = diet.get(norm_key(nombre), "")
        # El comentario del Geos se suma SÓLO si normaliza a alguna dieta
        # conocida: así entran las dietas de quien no aparece en el reporte de
        # Dietas, sin arrastrar comentarios operativos (VIP, luna de miel, …)
        # al campo que se muestra en la app.
        cg = (r.get("obs_geos") or "").strip()
        if cg and obs_to_tags(cg) and norm_key(cg) not in norm_key(obs):
            obs = f"{obs} · {cg}".strip(" ·")
        rows.append((
            hab, nombre, _to_int(r.get("edad")),
            (r.get("nac") or "").strip().upper(),
            (r.get("grupo") or "").strip(),
            ind, outd, obs,
        ))
    return rows


# ── Firebase (mismo mecanismo que sync_rol.py) ───────────────────────────────

def get_token():
    from google.oauth2 import service_account
    from google.auth.transport.requests import Request as GoogleAuthRequest
    key_data = json.loads(os.environ["FIREBASE_KEY"])
    creds = service_account.Credentials.from_service_account_info(
        key_data,
        scopes=[
            "https://www.googleapis.com/auth/firebase.database",
            "https://www.googleapis.com/auth/userinfo.email",
            # Storage: sólo para borrar las fotos de viajeros vencidas (purgar_fotos).
            "https://www.googleapis.com/auth/devstorage.read_write",
        ],
    )
    creds.refresh(GoogleAuthRequest())
    return creds.token


# ── Notas del equipo (dato flexible) ─────────────────────────────────────────
# Viven en /viajeros_notas/{pid}, FUERA de /viajeros/current — que se sobreescribe
# entero cada media hora y se las llevaría puestas.
NOTAS_PATH   = "viajeros_notas"
NOTAS_GRACIA = 2 * 24 * 3600 * 1000      # ms: se borran un par de días post check-out


def fb_get(token, path, params=None):
    import requests
    r = requests.get(f"{DB_URL}/{path}.json",
                     headers={"Authorization": f"Bearer {token}"},
                     params=params or {}, timeout=20)
    if not r.ok:
        raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
    return r.json()


def fb_delete(token, path):
    import requests
    r = requests.delete(f"{DB_URL}/{path}.json",
                        headers={"Authorization": f"Bearer {token}"}, timeout=20)
    if not r.ok:
        raise RuntimeError(f"{r.status_code}: {r.text[:200]}")


def purgar_notas(token, doc):
    """Marca vivas las notas de quien está en casa y borra las que ya vencieron.

    LA REGLA QUE NO SE NEGOCIA: si el roster viene vacío, NO se purga nada. Un
    solo sync fallido —pasó con el comedor el 21-08— borraría las notas de todo
    el lodge, y no hay de dónde recuperarlas.

    Sólo se tocan los pid que YA tienen notas (lectura shallow), así que el
    costo no crece con la ocupación: hoy son un puñado, no 90.
    """
    activos = {t.get("pid") for hab in (doc.get("habs") or {}).values() for t in hab if t.get("pid")}
    if not activos:
        print("[sync-viajeros] notas: roster vacío — NO se purga nada.")
        return
    try:
        con_notas = fb_get(token, NOTAS_PATH, {"shallow": "true"}) or {}
    except Exception as e:
        print(f"[sync-viajeros] notas: no pude leer el índice ({e}); no se purga.")
        return
    ahora, refrescados, borrados = int(time.time() * 1000), 0, 0
    for pid in list(con_notas):
        try:
            if pid in activos:
                # Sigue en casa: se corre el reloj del vencimiento.
                fb_put(token, f"{NOTAS_PATH}/{pid}/_visto", ahora)
                refrescados += 1
                continue
            visto = fb_get(token, f"{NOTAS_PATH}/{pid}/_visto")
            if not isinstance(visto, (int, float)):
                # Sin marca (notas viejas o escritas fuera de este flujo): se le
                # pone una ahora y se decide en la próxima corrida. Nunca borrar
                # por falta de dato.
                fb_put(token, f"{NOTAS_PATH}/{pid}/_visto", ahora)
                continue
            if ahora - visto > NOTAS_GRACIA:
                fb_delete(token, f"{NOTAS_PATH}/{pid}")
                borrados += 1
        except Exception as e:
            print(f"[sync-viajeros] notas: problema con '{pid}' ({e}); se deja como está.")
    print(f"[sync-viajeros] notas: {len(con_notas)} con contenido · "
          f"{refrescados} en casa · {borrados} purgadas (gracia {NOTAS_GRACIA // 86400000} días)")


# ── Fotos de viajeros (2026-11) ──────────────────────────────────────────────
# Los BYTES viven en Firebase Storage (viajeros_fotos/{pid}/{ts}.jpg) y el índice
# en /viajeros_fotos/{pid} = {path, ts, out, outAt?, hab, autor?, w, h, _visto?}.
# Son fotos de huéspedes —datos personales— y se borran solas. La regla la eligió
# el owner (2026-11-03): el día del OUT, pasada la hora de salida de PGO; sin
# hora, desde las 18:00. Es la MISMA que vjFotoCorte() en index.html: si cambia
# una, la otra. La app también deja de mostrarlas en ese momento, así que este
# borrado nunca llega "tarde" a la pantalla; llega a tiempo al disco.
#
# Corre en cada sync (cada hora), con el service account: no depende de que
# alguien abra la página. Tres casos además del normal:
#   · se fue ANTES de su OUT (desaparece del roster): se borra a las 24 h de la
#     última vez que se lo vio. El margen es para un sync que trajo un roster
#     incompleto: un solo hueco no borra nada.
#   · roster vacío: no se purga NADA (la misma regla que las notas).
#   · miniatura ({ts}-m.jpg, la burbuja de la grilla): va y viene con su foto.
#   · huérfanas: un archivo en Storage sin índice (subió y la base no contestó,
#     o el reemplazo no alcanzó a borrar la vieja) se borra a las 2 h; un índice
#     que apunta a un archivo que ya no existe, también.
FOTOS_PATH           = "viajeros_fotos"
FOTOS_BUCKET         = "explora-cafe-orders.firebasestorage.app"
FOTOS_CORTE_SIN_HORA = "18:00"
FOTOS_GRACIA_AUSENTE = 24 * 3600 * 1000   # ms: desapareció del roster antes del OUT
FOTOS_HUERFANA_MS    = 2 * 3600 * 1000    # ms: subida a medias / reemplazo a medias
GCS_API              = "https://storage.googleapis.com/storage/v1"


def ahora_chile():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("America/Santiago"))
    except Exception:
        return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3)))


def foto_corte(out, out_at):
    """'YYYY-MM-DDTHH:MM' desde el que la foto está vencida, o '' si no hay OUT."""
    if not out:
        return ""
    if out_at and len(out_at) > 10 and out_at[:10] == out:
        return out_at[:16]
    return f"{out}T{FOTOS_CORTE_SIN_HORA}"


def decidir_foto(entrada, tr, ahora_iso, ahora_ms):
    """Qué hacer con una foto. Pura (sin red), para poder probarla.

    entrada: el índice de /viajeros_fotos/{pid}. tr: el viajero en el roster de
    este sync, o None si no está. Devuelve (accion, motivo, cambios):
      ("borrar", motivo, None) · ("visto", None, {campos a refrescar}) · ("esperar", None, None)
    """
    if tr is not None:
        # En casa. Manda el roster: una estadía extendida corre el OUT.
        out = tr.get("out") or entrada.get("out") or ""
        out_at = tr.get("outAt") if tr.get("out") == out else ""
        if out and ahora_iso >= foto_corte(out, out_at):
            return "borrar", "check-out", None
        cambios = {"_visto": ahora_ms}
        if out and out != entrada.get("out"):
            cambios["out"] = out
        if out_at and len(out_at) > 10 and out_at[:16] != entrada.get("outAt"):
            cambios["outAt"] = out_at[:16]
        return "visto", None, cambios
    # Fuera del roster: se decide con lo que se guardó al subirla.
    out = entrada.get("out") or ""
    out_at = entrada.get("outAt") or ""
    if out and ahora_iso >= foto_corte(out, out_at):
        return "borrar", "check-out (ya fuera del roster)", None
    visto = entrada.get("_visto")
    if not isinstance(visto, (int, float)):
        visto = entrada.get("ts")     # se subió desde la ficha: en ese momento estaba
    if isinstance(visto, (int, float)) and ahora_ms - visto > FOTOS_GRACIA_AUSENTE:
        return "borrar", "se fue antes del OUT", None
    return "esperar", None, None


def foto_mini(path):
    """La miniatura de la grilla vive junto a su foto: {ts}.jpg → {ts}-m.jpg
    (index.html, vjFotoMiniPath). Se borra con ella y nunca cuenta como huérfana
    mientras su foto esté viva."""
    return path[:-4] + "-m.jpg" if isinstance(path, str) and path.endswith(".jpg") else ""


def _gcs_obj(nombre):
    from urllib.parse import quote
    return f"{GCS_API}/b/{FOTOS_BUCKET}/o/{quote(nombre, safe='')}"


def gcs_listar(token, prefijo):
    import requests
    out, page = [], None
    while True:
        params = {"prefix": prefijo, "fields": "items(name,timeCreated),nextPageToken"}
        if page:
            params["pageToken"] = page
        r = requests.get(f"{GCS_API}/b/{FOTOS_BUCKET}/o", params=params,
                         headers={"Authorization": f"Bearer {token}"}, timeout=20)
        if not r.ok:
            raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        j = r.json()
        out.extend(j.get("items") or [])
        page = j.get("nextPageToken")
        if not page:
            return out


def gcs_borrar(token, nombre):
    """True si quedó borrado (o ya no estaba)."""
    import requests
    r = requests.delete(_gcs_obj(nombre), headers={"Authorization": f"Bearer {token}"}, timeout=20)
    if r.ok or r.status_code == 404:
        return True
    raise RuntimeError(f"{r.status_code}: {r.text[:200]}")


def fb_patch(token, path, data):
    import requests
    r = requests.patch(f"{DB_URL}/{path}.json", headers={"Authorization": f"Bearer {token}"},
                       json=data, timeout=20)
    if not r.ok:
        raise RuntimeError(f"{r.status_code}: {r.text[:200]}")


def _ms_iso(s):
    try:
        return int(datetime.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp() * 1000)
    except Exception:
        return None


def purgar_fotos(token, doc, simular=False):
    """Borra de Storage y de la base las fotos vencidas y las huérfanas.

    Nunca tumba el sync: cualquier error se loguea y la foto queda para la
    próxima corrida (una hora después). Con `simular`, sólo dice qué haría.
    Los logs llevan pid y motivo, nunca la imagen ni otros datos del huésped.
    """
    tag = "[sync-viajeros] fotos:"
    roster = {t.get("pid"): t for hab in (doc.get("habs") or {}).values() for t in hab if t.get("pid")}
    if not roster:
        print(f"{tag} roster vacío — NO se purga nada.")
        return
    # Las llegadas de mañana cuentan como presentes: el rotulador les sube la
    # cara el día antes, y sin esto la foto se vería "fuera del roster" (y a
    # las 24 h, borrada como "se fue antes del OUT").
    for x in doc.get("llegadas") or []:
        if x.get("pid") and x["pid"] not in roster:
            roster[x["pid"]] = x
    try:
        indice = fb_get(token, FOTOS_PATH) or {}
    except Exception as e:
        print(f"{tag} no pude leer el índice ({e}); no se purga.")
        return
    if not isinstance(indice, dict):
        indice = {}
    ahora = ahora_chile()
    ahora_iso, ahora_ms = ahora.strftime("%Y-%m-%dT%H:%M"), int(time.time() * 1000)
    pre = "(simulado) " if simular else ""
    borradas, vistas, vivas, ya_borrados = 0, 0, {}, set()
    for pid, ent in indice.items():
        if not isinstance(ent, dict) or not isinstance(ent.get("path"), str):
            continue
        try:
            accion, motivo, cambios = decidir_foto(ent, roster.get(pid), ahora_iso, ahora_ms)
            if accion == "borrar":
                print(f"{tag} {pre}borro '{pid}' ({motivo})")
                if not simular:
                    # Primero los bytes: si eso falla, el índice queda y se reintenta.
                    gcs_borrar(token, ent["path"])
                    try:
                        gcs_borrar(token, foto_mini(ent["path"]))
                    except Exception as e:     # queda como huérfana: la corrida siguiente
                        print(f"{tag} no pude borrar la miniatura de '{pid}' ({e}).")
                    fb_delete(token, f"{FOTOS_PATH}/{pid}")
                ya_borrados.add(ent["path"])
                ya_borrados.add(foto_mini(ent["path"]))
                borradas += 1
                continue
            vivas[ent["path"]] = (pid, ent)
            if accion == "visto":
                vistas += 1
                if not simular:
                    fb_patch(token, f"{FOTOS_PATH}/{pid}", cambios)
        except Exception as e:
            print(f"{tag} problema con '{pid}' ({e}); se deja para la próxima corrida.")
            vivas[ent["path"]] = (pid, ent)
    # Huérfanas, en las dos direcciones. Sin poder listar no se adivina nada.
    huerfanas = 0
    try:
        objetos = gcs_listar(token, FOTOS_PATH + "/")
    except Exception as e:
        print(f"{tag} no pude listar Storage ({e}); sin purga de huérfanas. "
              "¿El service account tiene permiso sobre el bucket? (ARCHITECTURE §4.6)")
        objetos = None
    if objetos is not None:
        existentes = set()
        minis_vivas = {foto_mini(p) for p in vivas}
        for o in objetos:
            nombre = o.get("name") or ""
            existentes.add(nombre)
            if nombre in vivas or nombre in minis_vivas or nombre in ya_borrados:
                continue
            creado = _ms_iso(o.get("timeCreated"))
            if creado is None or ahora_ms - creado < FOTOS_HUERFANA_MS:
                continue    # puede ser una subida en curso: el índice llega después
            try:
                print(f"{tag} {pre}borro archivo huérfano {nombre.split('/')[1] if '/' in nombre else nombre}")
                if not simular:
                    gcs_borrar(token, nombre)
                huerfanas += 1
            except Exception as e:
                print(f"{tag} problema borrando huérfano ({e}).")
        for path, (pid, ent) in vivas.items():
            ts = ent.get("ts")
            if path in existentes or not isinstance(ts, (int, float)) or ahora_ms - ts < FOTOS_HUERFANA_MS:
                continue
            try:
                print(f"{tag} {pre}borro índice sin archivo '{pid}'")
                if not simular:
                    fb_delete(token, f"{FOTOS_PATH}/{pid}")
                huerfanas += 1
            except Exception as e:
                print(f"{tag} problema con el índice de '{pid}' ({e}).")
    print(f"{tag} {pre}{len(indice)} en el índice · {vistas} en casa · {borradas} vencidas borradas · "
          f"{huerfanas} huérfanas · corte {ahora_iso} (Chile)")


def fb_put(token, path, data):
    """El token va en la cabecera, no en la query.

    Con ?access_token=… el token entraba en la URL y, ante un error, requests lo
    imprimía completo en el traceback del log de Actions (pasó el 2026-08-07).
    """
    import requests
    r = requests.put(
        f"{DB_URL}/{path}.json",
        headers={"Authorization": f"Bearer {token}"},
        json=data,
        timeout=20,
    )
    if not r.ok:      # el cuerpo dice QUÉ rechazó Firebase; el status solo dice 400
        raise SystemExit(f"[sync-viajeros] Firebase rechazó el PUT ({r.status_code}): {r.text[:300]}")


# ── Main ──────────────────────────────────────────────────────────────────────

def print_summary(doc):
    habs = doc["habs"]
    travelers = [t for hab in habs.values() for t in hab]
    ninos = [t for t in travelers if t["edad"] <= 12]
    by_tag = {}
    for t in travelers:
        for tag in t["tags"]:
            by_tag.setdefault(tag, []).append(t["nombre"])
    print(f"[sync-viajeros] {doc['date']} · {len(habs)} habs · {len(travelers)} viajeros · {len(ninos)} niños (≤12)")
    for tag in sorted(by_tag):
        print(f"  {tag:28s} {len(by_tag[tag]):2d}  {', '.join(by_tag[tag])}")
    salen = [t["nombre"] for t in travelers if t["out"] == doc["date"]]
    print(f"  salen el {doc['date']:14s} {len(salen):2d}  {', '.join(salen)}")


def print_comedor(doc):
    """Quién NO tiene cubierto, por servicio y por grupo.

    La pregunta se repite cada vez que las dos cifras se separan: si hay 79 en
    el lodge y sólo 46 cenan, ¿dónde están los otros 33? El reporte de PGO ya
    trae la respuesta por grupo (cubiertos asignados vs pax del grupo); esto
    solo la pone en el log en vez de obligar a abrir PGO a mano.

    Nombres de grupo y horas de movimiento, nunca las observaciones — ahí
    viajan las restricciones por persona.
    """
    com = doc.get("comedor") or {}
    grupos = com.get("grupos") or []
    if not grupos:
        return
    hoy = com.get("totales") or {}
    if hoy:
        print(f"[sync-viajeros] cubiertos HOY · desayunos={hoy.get('desayunos')} "
              f"almuerzo salón={hoy.get('almuerzos')} full={hoy.get('full')} "
              f"terreno={hoy.get('terreno')} cena={hoy.get('cena')}")
    # El desglose de abajo es de MAÑANA: el detalle por grupo de PGO describe
    # el día siguiente, no hoy.
    tot = com.get("totalesManana") or {}
    print(f"[sync-viajeros] comedor MAÑANA · {len(grupos)} grupos · n={tot.get('n')} "
          f"desayunos={tot.get('desayunos')} almuerzos={tot.get('almuerzos')} cena={tot.get('cena')}")
    for etiqueta, campo in (("desayuno", None), ("almuerzo", "almuerzos"), ("cena", "cena")):
        faltan = []
        for g in grupos:
            cub = (g.get("dt", 0) + g.get("dr", 0)) if campo is None else g.get(campo, 0)
            hueco = g.get("n", 0) - cub
            if hueco > 0:
                faltan.append((g, hueco))
        if not faltan:
            continue
        print(f"  {etiqueta}: {sum(h for _, h in faltan)} sin cubierto "
              f"en {len(faltan)} de {len(grupos)} grupos")
        for g, hueco in sorted(faltan, key=lambda x: -x[1]):
            habs = ",".join(g.get("habs") or []) or "—"
            print(f"    -{hueco:2d}  {(g.get('grupo') or '')[:26]:26s} hab {habs:14s} "
                  f"n={g.get('n')} {g.get('mov', '')}")


def _arg_value(flag):
    """Valor que sigue a un flag en argv, o None (p.ej. --date 2026-07-26)."""
    if flag in sys.argv:
        i = sys.argv.index(flag)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


def main():
    # --explore corta antes que todo lo demás: sólo lee y perfila, nunca escribe
    # Firebase ni construye el doc. Es el modo de calibración de §4.1.
    if "--explore" in sys.argv:
        cual = _arg_value("--explore")
        paths = (PGO_EXPLORE_PATHS if not cual or cual.startswith("--")
                 else {k: v for k, v in PGO_EXPLORE_PATHS.items() if k in cual.split(",")})
        if not paths:
            raise SystemExit(f"[explore] Nada que explorar. Disponibles: {', '.join(PGO_EXPLORE_PATHS)}")
        print(f"[explore] Reportes a perfilar: {', '.join(paths)}")
        pgo_explore(paths, _arg_value("--date"), dump="--dump-html" in sys.argv,
                    trace_net="--trace-net" in sys.argv,
                    introspect="--introspect" in sys.argv)
        print("\n[explore] Listo — Firebase NO fue modificado.")
        return

    from_pgo = "--from-pgo" in sys.argv
    if from_pgo:
        date_str = _arg_value("--date")   # None = usar el día que PGO ya muestra
        print("[sync-viajeros] PGO — login y lectura de reportes "
              f"({date_str or 'fecha por defecto de PGO'})...")
        geos, dietas, date_str, horas, totales, comedor, cumples, roster_api, nacnames, rde, manana, crs, llegadas = pgo_fetch(
            date_str,
            dump="--dump-html" in sys.argv,
            trace_net="--trace-net" in sys.argv)
        print(f"[sync-viajeros] Fecha efectiva del reporte: {date_str}")
        if roster_api is not None:
            # Las observaciones se siguen cruzando desde el reporte de Dietas:
            # los campos de dieta de la API traen menos casos (§4.2).
            rows = parse_roster_con_dietas(roster_api, dietas)
        else:
            rows = parse_pgo(geos, dietas, date_str)
        # TERCERA fuente de restricciones: el texto por persona del comedor.
        # Se suma a lo que ya haya, nunca lo reemplaza.
        # El filtro de salientes sólo corresponde si el detalle del comedor NO
        # es de hoy: con el detalle del día correcto, excluirlos borraría las
        # restricciones reales de quienes justamente se están atendiendo hoy.
        dia_grupos = (comedor or {}).get("diaGrupos")
        rows, n_com = cruzar_obs_comedor(
            rows, comedor, None if dia_grupos == "hoy" else date_str)
        if n_com:
            print(f"[sync-viajeros] comedor → obs: {n_com} observaciones por persona sumadas")
        print(f"[sync-viajeros] PGO: {len(geos)} filas Geos · {len(dietas)} filas Dietas → {len(rows)} viajeros")
        expl = exploraciones_por_nombre(geos)
        # El CRS viaja por el mismo canal que las exploraciones (por nombre;
        # build_doc copia esas claves a la ficha tal cual). Lo usa el
        # importador de pasaportes para saber de quién es cada archivo.
        for k, c in (crs or {}).items():
            expl.setdefault(k, {})["crs"] = c
        doc = build_doc(rows, date_str, "pgo", horas, totales, comedor, cumples, nacnames, expl,
                        rde, manana)
        # Aparte de `habs`: sólo los lee el rotulador (y la purga de fotos).
        en_casa = {t.get("pid") for hab in doc["habs"].values() for t in hab}
        llegadas = [x for x in (llegadas or []) if x["pid"] not in en_casa]
        # Hora REAL de llegada (reportInOut de mañana, por hab): el rush
        # nocturno cuenta como LLEGAN a los que entran a tiempo para desayunar.
        hm = (manana or {}).get("horas") or {}
        for x in llegadas:
            ia = (hm.get(x.get("hab")) or {}).get("inAt") or ""
            if ia[:10] == x.get("in") and len(ia) > 10:
                x["inAt"] = ia
        if llegadas:
            doc["llegadas"] = llegadas
    else:
        doc = build_doc(SEED_ROWS, REPORT_DATE, "seed")

    if "--emit-json" in sys.argv:
        out_path = sys.argv[sys.argv.index("--emit-json") + 1]
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
        print(f"[sync-viajeros] JSON escrito en {out_path}")
        return

    print_summary(doc)
    print_comedor(doc)

    if "--debug" in sys.argv:
        print("[sync-viajeros] Modo debug — Firebase no modificado.")
        return

    if not from_pgo and "--seed" not in sys.argv:
        print("[sync-viajeros] Nada que hacer: usa --seed, --from-pgo, --debug o --emit-json.")
        return

    print("[sync-viajeros] Autenticando con Firebase...")
    token = get_token()
    fb_put(token, "viajeros/current", doc)
    print("[sync-viajeros] OK /viajeros/current")
    # Después de escribir, no antes: si el PUT falla, el roster de este doc no
    # se publicó y no corresponde tomar decisiones de borrado con él.
    purgar_notas(token, doc)
    try:
        purgar_fotos(token, doc, simular="--fotos-simular" in sys.argv)
    except Exception as e:      # la purga de fotos nunca tumba el sync del roster
        print(f"[sync-viajeros] fotos: la purga falló ({e}); se reintenta en la próxima corrida.")
    print("[sync-viajeros] Listo.")


if __name__ == "__main__":
    main()
