"""SPECTRA engine."""
import os
import sys

# Other software (e.g. PostgreSQL/PostGIS on Windows) sets PROJ_LIB / PROJ_DATA / GDAL_DATA
# system-wide to its own, older PROJ database. rasterio and pyproj ship their own; a foreign
# path makes every CRS lookup fail ("EPSG code is unknown"). Drop paths that are not ours.
for _var in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
    _val = os.environ.get(_var)
    if _val and not os.path.abspath(_val).lower().startswith(os.path.abspath(sys.prefix).lower()):
        os.environ.pop(_var, None)
