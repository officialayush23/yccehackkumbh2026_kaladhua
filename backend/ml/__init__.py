"""Model-based retrievals for SPECTRA (run from backend/.venv-ml).

- prosail_sim / regress: hybrid PROSAIL retrieval of leaf chlorophyll (Cab), canopy
  chlorophyll content (CCC), leaf water (Cw) and LAI for Sentinel-2 and EMIT.
- mdn: pretrained Mixture Density Network (Pahlevan et al. 2020) for chl-a and TSS
  on Sentinel-2 water pixels.

Nothing in this package is imported by the engine; outputs are written as .npy
files next to each scene's cube.
"""
ML_VERSION = "ml-0.1"
