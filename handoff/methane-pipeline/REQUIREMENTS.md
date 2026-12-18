# Package versions

## Laptop (records step, API, tests, Modal client)

Python 3.11.8. These versions were taken from `backend\.venv\Scripts\python.exe -m pip freeze` and filtered to the packages the methane pipeline uses:

```
affine==3.0.1
anyio==4.16.0
fastapi==0.168.3
h5netcdf==1.9.0
h5py==3.16.0
httpx==0.29.0
modal==1.7.1
numpy==2.4.6
pillow==13.0.0
pydantic==2.14.4
pydantic-settings==2.16.4
pytest==9.2.0
rasterio==1.4.4
requests==2.34.2
scipy==1.17.1
shapely==2.2.0
starlette==1.11.0
torch==2.5.1+cu121
uvicorn==0.58.0
```

What each package is for:
- **numpy, scipy, rasterio, affine, shapely, pillow:** the records step (arrays, connected patches, polygons, PNG overlays).
- **fastapi, starlette, pydantic, pydantic-settings, uvicorn:** the API.
- **requests:** the NASA CMR search.
- **modal:** client for the prep, pull and detect steps.
- **torch:** only the `--detector unet` path and `tests/test_ch4_records.py::test_feature_order_matches_service`.
- **pytest, httpx:** the tests (FastAPI's TestClient needs httpx).
- **h5netcdf, h5py:** the laptop engine's own EMIT readers. The CH4 records step does not need them.

PNG bytes are only byte-identical across machines with the same pillow and zlib build. Records JSON depends only on numpy, scipy, rasterio and shapely.

## Modal images (pinned in code, not on the laptop)

| image | file | pins |
|---|---|---|
| prep, pull, U-Net training (`spectra-ch4`) | `services/ch4/modal_app.py` | Python 3.11, `numpy<2.3`, `torch==2.5.1`, scipy, h5netcdf, h5py, rasterio, requests, spectral, mag1c from `git+https://github.com/markusfoote/mag1c.git` (unpinned) |
| detect (`spectra-ch4-pretrained`) | `services/ch4/pretrained_app.py` | Python 3.11, `tensorflow[and-cuda]==2.22.0`, MAPL at commit `709e5940765bf83e558d6c86f45c8581fa159d39`, `onboard-methane-detection==0.1.2`, `requests>=2.31`, h5netcdf, scipy; MAPL v4 weights from Kaggle (`vishalbatchu/emit-methane-plume-detection-and-quantification`, version 4) |

Unpinned packages in the Modal images (mag1c, scipy, h5netcdf, rasterio, spectral) can change when the image is rebuilt. Pin them before relying on bit-identical prep output across image rebuilds.
