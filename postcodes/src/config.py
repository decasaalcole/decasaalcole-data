from typing import NamedTuple
import os

PROVINCES = ("alicante", "castellon", "valencia")

DEFAULTS = {
    "working_dir": os.getcwd(),
    "province": "all",
    "threads": 3,
}

# Layer of the CartoCiudad GeoPackage with the street number points
STREET_NUMBERS_LAYER = "portalpk_publi"

# Output field names and their names in the CartoCiudad layer
STREET_NUMBERS_FIELDS = {
    "id_porpk": "id_porpk",
    "codigo_postal": "cod_postal",
    "tipo_vial": "tipo_vial",
    "poblacion": "poblacion",
}

CLUSTERING_PARAMETERS = {
    "eps": 250,
    "min_samples": 20,
    "metric": "euclidean",
}

# Warn when another cluster has at least this share of the points of the largest
# one and is further than this distance in meters, as the centroid may jump
# between them on the next data refresh
NEAR_TIE = {
    "min_ratio": 0.9,
    "min_distance": 2000,
}

class Config(NamedTuple):
    """
    Application configuration
    """

    working_dir: str = DEFAULTS["working_dir"]
    province: str = DEFAULTS["province"]
    threads: int = DEFAULTS["threads"]
