import logging
import os
import json
import time
from typing import List, Dict, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests
import pandas as pd

logger = logging.getLogger(__name__)

API_BASE_URL = "https://xacen-backend.gva.es/xacen-backend/api/v1/"

DETAIL_ENDPOINTS = [
    ("niveles", "centro/nivelesAutorizados"),
    ("horario", "centro/jornadas"),
    ("info", "centro/informacionAdicional"),
    ("servicios", "simbolos/servicios"),
    ("programaLinguistico", "centro/programaLinguistico"),
]

# Ownership labels of the API (in uppercase) and the ones the web app expects
REGIMEN_LABELS = {
    "PÚBLICO": "PÚBLICO",
    "PRIVADO NO CONCERTADO": "PRIVADO",
    "PRIVADO CONCERTADO": "PRIVADO - CONCERTADO",
}

# Manual corrections of registry errors, by school code. Each one has the wrong
# value, so it stops being applied once the registry changes it.
CORRECTIONS = {
    # CEIP W.A. Mozart (Loriguilla): 46396 has no addresses in CartoCiudad
    "46004875": {"cp": ("46396", "46393")},
    # IES Alcalans (Montserrat): the registry has 0,0. Location from OSM way 244451346
    "46023924": {"lat": ("0", "39.3558"), "long": ("0", "-0.6067")},
}


class UnknownRegimenError(ValueError):
    """The API returned an ownership label that is not in REGIMEN_LABELS."""


class SchoolScraper:
    """
    Scraper for school data from the Valencian Community's education portal.

    Fetches the paginated school list from the public xacen-backend API,
    then enriches each school with detail endpoints (levels, schedule,
    services, etc.).
    """

    def __init__(self):
        self.api_base = os.getenv("API_BASE_URL", API_BASE_URL)
        self.request_timeout = int(os.getenv("REQUEST_TIMEOUT", "30"))
        self.max_retries = int(os.getenv("MAX_RETRIES", "3"))
        self.output_dir = os.getenv("OUTPUT_DIR", "./data")
        self.request_delay = float(os.getenv("REQUEST_DELAY", "0"))
        self.idioma = os.getenv("IDIOMA", "es")

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Origin": "https://ceice.gva.es",
                "User-Agent": (
                    "Mozilla/5.0 (X11; Linux x86_64; rv:132.0) "
                    "Gecko/20100101 Firefox/132.0"
                ),
            }
        )

    def _api_get(self, endpoint: str, params: Optional[dict] = None):
        """GET request with retry."""
        url = f"{self.api_base}{endpoint}"

        for attempt in range(self.max_retries):
            try:
                resp = self.session.get(
                    url, params=params, timeout=self.request_timeout
                )
                resp.raise_for_status()
                return resp.json()
            except requests.exceptions.RequestException as e:
                if attempt == self.max_retries - 1:
                    raise
                wait = 2 ** attempt
                logger.warning(
                    f"Retry {attempt + 1}/{self.max_retries} for {endpoint}: {e} "
                    f"(waiting {wait}s)"
                )
                time.sleep(wait)

    # ------------------------------------------------------------------
    # School list
    # ------------------------------------------------------------------

    def _fetch_all_schools(self, limit: int = 0) -> List[Dict]:
        all_schools: List[Dict] = []
        page = 0

        while True:
            logger.info(f"Fetching school list page {page}...")
            data = self._api_get(
                "guiadecentros/listaCentrosAulariosLibre",
                params={
                    "idioma": self.idioma,
                    "textoBusqueda": "",
                    "numLlamada": page,
                },
            )

            schools = data.get("listaCentros", [])
            all_schools.extend(schools)

            sin_datos = data.get("SinDatos")
            if sin_datos is None:
                logger.warning("API response missing 'SinDatos' field, continuing pagination")
                sin_datos = False
            if sin_datos or not schools:
                break
            if limit > 0 and len(all_schools) >= limit:
                break
            page += 1

            if self.request_delay > 0:
                time.sleep(self.request_delay)

        logger.info(f"Fetched {len(all_schools)} schools in {page + 1} pages")
        return all_schools

    # ------------------------------------------------------------------
    # School details
    # ------------------------------------------------------------------

    def _fetch_school_details(self, code: str) -> Dict:
        params = {"codCentro": code, "idioma": self.idioma}
        details = self._api_get("centro/datosGenerales", params)

        for key, endpoint in DETAIL_ENDPOINTS:
            try:
                result = self._api_get(endpoint, params)
                if not result:
                    continue

                if key == "servicios":
                    for item in result:
                        item.pop("icono", None)

                details[key] = result
            except Exception as e:
                logger.warning(f"Failed to fetch {key} for {code}: {e}")

        return details

    @staticmethod
    def _transform_to_legacy_format(details: Dict) -> Dict:
        """Map API response fields to the legacy output schema."""
        result: Dict = {}

        result["cif"] = details.get("cif", "")
        result["codigo"] = details.get("codCentro", "")
        result["com"] = details.get("denomComarca", "")
        result["cp"] = details.get("cp", "")
        result["denGenEs"] = details.get("denomCentro", "")
        result["deno"] = details.get("denomGenerica", "")
        result["dir"] = details.get("direccion", "")
        result["email"] = details.get("email", "")

        # horario: already a list of strings from the API
        result["horario"] = details.get("horario", [])

        # info: API returns [{informacion, enlace}] → flatten to list of strings
        raw_info = details.get("info", [])
        if raw_info and isinstance(raw_info[0], dict):
            result["info"] = [
                item["informacion"]
                for item in raw_info
                if item.get("informacion")
            ]
        else:
            result["info"] = raw_info

        # inst: API returns servicios [{denominacion, ...}] → list of strings
        raw_servicios = details.get("servicios", [])
        result["inst"] = [
            item["denominacion"]
            for item in raw_servicios
            if item.get("denominacion")
        ]

        result["lat"] = details.get("latitud", "")
        result["long"] = details.get("longitud", "")
        result["muni"] = details.get("localidad", "")

        # niveles: rename fields to match legacy format
        raw_niveles = details.get("niveles", [])
        result["niveles"] = [
            {
                "nivel": n.get("denomNivel", ""),
                "uni_auto": str(n.get("unidadesAutorizadas", "")),
                "pues_auto": str(n.get("puestosAutorizados", "")),
                "uni_act": str(n.get("unidadesActivas", "")),
                "pues_act": str(n.get("puestosActivos", "")),
            }
            for n in raw_niveles
        ]

        regimen = (details.get("regimen") or "").strip().upper()
        if regimen not in REGIMEN_LABELS:
            raise UnknownRegimenError(
                f"Unknown regimen '{regimen}' in school {result['codigo']}, "
                "add it to REGIMEN_LABELS"
            )
        result["reg"] = REGIMEN_LABELS[regimen]
        result["tel"] = details.get("telefono", "")
        result["titular"] = details.get("titular", "")

        SchoolScraper._fix_registry_errors(result)
        return result

    @staticmethod
    def _fix_registry_errors(school: Dict) -> None:
        """Correct in place the known errors of the registry."""
        code = school["codigo"]

        # The region has latitudes around 39 and longitudes from -1.6 to 0.6
        try:
            lat, long = float(school["lat"]), float(school["long"])
        except (TypeError, ValueError):
            logger.warning(f"School {code} has no valid coordinates")
        else:
            if abs(lat) < 2 and 37 < long < 41:
                school["lat"], school["long"] = school["long"], school["lat"]
                logger.warning(f"School {code} had swapped coordinates, fixed")

        for field, (wrong, right) in CORRECTIONS.get(code, {}).items():
            if school[field] == wrong:
                school[field] = right
                logger.warning(f"School {code}: {field} {wrong} replaced by {right}")

    def _process_school(self, school: Dict) -> Optional[Dict]:
        code = school.get("codCentro")
        if not code:
            return None
        try:
            details = self._fetch_school_details(code)
            if self.request_delay > 0:
                time.sleep(self.request_delay)
            return self._transform_to_legacy_format(details)
        except requests.exceptions.RequestException as e:
            logger.error(f"Failed to process school {code}: {e}")
            return None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def scrape_schools(self, subset: int = 0, threads: int = 1) -> List[Dict]:
        schools = self._fetch_all_schools(limit=subset)

        if subset > 0:
            schools = schools[:subset]
            logger.warning(f"⚠  Only processing {len(schools)} schools (subset)")

        logger.info(
            f"Fetching details for {len(schools)} schools "
            f"with {threads} thread(s)..."
        )

        results: List[Dict] = []
        failures = 0

        if threads <= 1:
            for i, school in enumerate(schools):
                result = self._process_school(school)
                if result:
                    results.append(result)
                else:
                    failures += 1
                if (i + 1) % 50 == 0:
                    logger.info(f"Progress: {i + 1}/{len(schools)}")
        else:
            with ThreadPoolExecutor(max_workers=threads) as pool:
                futures = {
                    pool.submit(self._process_school, s): s for s in schools
                }
                for i, future in enumerate(as_completed(futures)):
                    result = future.result()
                    if result:
                        results.append(result)
                    else:
                        failures += 1
                    if (i + 1) % 50 == 0:
                        logger.info(f"Progress: {i + 1}/{len(schools)}")

        if not results:
            raise RuntimeError("No schools scraped successfully — aborting to avoid saving empty output")

        failure_rate = failures / len(schools) if schools else 0
        if failure_rate > 0.5:
            raise RuntimeError(
                f"Aborting: {failures}/{len(schools)} schools failed ({failure_rate:.0%})"
            )

        logger.info(f"Saving data for {len(results)} schools")
        self._save_data(results)
        self._save_metadata(results)
        return results

    def scrape_specific_schools(self, school_codes: List[str]) -> List[Dict]:
        results: List[Dict] = []
        for code in school_codes:
            try:
                logger.info(f"Fetching details for school {code}")
                details = self._fetch_school_details(code)
                results.append(self._transform_to_legacy_format(details))
                if self.request_delay > 0:
                    time.sleep(self.request_delay)
            except UnknownRegimenError:
                raise
            except Exception as e:
                logger.error(f"Failed to fetch school {code}: {e}")

        if results:
            self._save_data(results)
            self._save_metadata(results)
        return results

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def _save_data(self, data: List[Dict]) -> None:
        os.makedirs(self.output_dir, exist_ok=True)
        encoding = os.getenv("ENCODING", "utf-8")

        self._save_csv(data, encoding)
        self._save_json(data, encoding)

    def _save_csv(self, data: List[Dict], encoding: str) -> None:
        output_file = os.path.join(self.output_dir, "schools.csv")
        df = pd.DataFrame(data)
        df.to_csv(output_file, index=False, encoding=encoding)
        logger.info(f"Saved {len(data)} schools to {output_file} (CSV)")

    def _save_json(self, data: List[Dict], encoding: str) -> None:
        output_file = os.path.join(self.output_dir, "schools.json")
        cleaned = []
        for school in data:
            entry = {
                k: v
                for k, v in school.items()
                if v and v != [] and v != {}
            }
            if "niveles" in entry:
                entry["niveles"] = [
                    {k: v for k, v in level.items() if v}
                    for level in entry["niveles"]
                ]
            if "horario" in entry:
                entry["horario"] = [h for h in entry["horario"] if h]
            if "info" in entry:
                entry["info"] = [i for i in entry["info"] if i]
            if "inst" in entry:
                entry["inst"] = [i for i in entry["inst"] if i]
            cleaned.append(entry)

        with open(output_file, "w", encoding=encoding) as f:
            indent = None if len(cleaned) > 100 else 4
            json.dump(
                cleaned,
                f,
                ensure_ascii=False,
                separators=(",", ":"),
                indent=indent,
            )
        logger.info(f"Saved {len(data)} schools to {output_file} (JSON)")

    def _save_metadata(self, data: List[Dict]) -> None:
        metadata_file = os.path.join(self.output_dir, "schools.metadata.json")
        metadata = {
            "total_schools": len(data),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        with open(metadata_file, "w", encoding="utf-8") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=4)
        logger.info(f"Saved metadata to {metadata_file}")
