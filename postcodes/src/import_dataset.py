import logging
import os
import shutil
import zipfile

import fiona

from config import STREET_NUMBERS_FIELDS, STREET_NUMBERS_LAYER

logger = logging.getLogger("import_dataset")


class DatasetError(Exception):
    """A province dataset is missing or is not valid"""


def find_zip(downloads_dir: str, province: str) -> str:
    """
    Find the ZIP file of a province, the most recent one if there are several
    """
    candidates = []
    if os.path.isdir(downloads_dir):
        candidates = [
            os.path.join(downloads_dir, name)
            for name in os.listdir(downloads_dir)
            if province in name.lower() and name.lower().endswith(".zip")
        ]
    if not candidates:
        raise DatasetError(
            f"No ZIP file found for {province} in {downloads_dir}. "
            "Download it manually, see the README for details."
        )
    return max(candidates, key=os.path.getmtime)


def check_gpkg(gpkg_path: str) -> None:
    """
    Check that the GeoPackage has the street numbers layer with the expected fields
    """
    if STREET_NUMBERS_LAYER not in fiona.listlayers(gpkg_path):
        raise DatasetError(f"Layer {STREET_NUMBERS_LAYER} not found")

    with fiona.open(gpkg_path, layer=STREET_NUMBERS_LAYER) as src:
        missing = set(STREET_NUMBERS_FIELDS.values()) - set(src.schema["properties"])
        if missing:
            raise DatasetError(f"Missing fields: {', '.join(sorted(missing))}")
        if len(src) == 0:
            raise DatasetError(f"Layer {STREET_NUMBERS_LAYER} is empty")


def import_dataset(zip_path: str, gpkg_path: str) -> None:
    """
    Extract the GeoPackage from a ZIP file into gpkg_path. An existing file is
    only replaced once the new one has been checked.
    """
    # Same folder as the final file, so the last step is an atomic rename
    tmp_path = f"{gpkg_path}.tmp.gpkg"
    try:
        with zipfile.ZipFile(zip_path) as zip_ref:
            members = [
                name for name in zip_ref.namelist() if name.lower().endswith(".gpkg")
            ]
            if len(members) != 1:
                raise DatasetError(f"Expected one GPKG file, found {len(members)}")
            with zip_ref.open(members[0]) as source, open(tmp_path, "wb") as target:
                shutil.copyfileobj(source, target)

        check_gpkg(tmp_path)
        os.replace(tmp_path, gpkg_path)
    except (DatasetError, zipfile.BadZipFile, fiona.errors.FionaError) as e:
        raise DatasetError(f"Invalid dataset {zip_path}: {e}") from e
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    logger.info(f"Imported {zip_path} into {gpkg_path}")
