# Compute postcode centroids

## Install

Three options:

* You can use `pip install -r requirements.txt` into a virtual environment,
* If you have `uv` installed, run `uv sync` to get the the environment and dependencies installed at once
* If you have `docker` and the `compose` plugin, run `docker compose build` to create a local image with the dependencies ready

## Get the source data

The CartoCiudad datasets must be downloaded manually, since the CNIG download center asks for a human confirmation. For each data refresh:

1. Open <https://centrodedescargas.cnig.es/CentroDescargas/cartociudad>
2. Download the ZIP files for Alicante, Castellón, and Valencia
3. Save them, without extracting them, in the `data/downloads` folder:

```text
data/downloads/
├── CARTOCIUDAD_CALLEJERO_ALICANTE.zip
├── CARTOCIUDAD_CALLEJERO_CASTELLON.zip
└── CARTOCIUDAD_CALLEJERO_VALENCIA.zip
```

The file name must contain the province name. If there are several files for a province, the most recent one is used.

## Running the script

The `main.py` script does the following:

* Imports the geopackages for the three Valencian provinces from the ZIP files in `data/downloads` into a `data/provinces` folder, replacing the previous ones. If a ZIP file is missing or not valid the script stops with an error
* From each geopackage, extracts all the different street number points into CSVs per postcode into the folders `data/postcodes/[alicante|castellon|valencia]`, removing the CSVs from previous runs.
* Then for each postcode CSV it computes the centroid following these steps:
  * Compute a `DBSCAN` clustering using the parameters in `src/config.py`
  * From the clusters that are not considered noise, compute the center and the closest point in the original dataset
  * Return the largest along with the number of points considered and their percentage
  * Log a warning if another cluster is similar in size and far from the largest one, since the centroid may jump between them on the next refresh. The limits are defined in `NEAR_TIE` in `src/config.py`
  * Store the result in `data/postcodes.csv` 

The script is documented and running `main.py -h` will provide the settings available to change the log level, process a single province, etc.

To use the `docker` recipe, just run `docker compose run postcodes` with the same options (so probably start with `--help`).
