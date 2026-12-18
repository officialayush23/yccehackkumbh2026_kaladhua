"""Start training on the deployed app, so the jobs keep running if the laptop loses its connection.

  modal deploy services/ch4seg/modal_app.py
  python services/ch4seg/launch.py 15        # minutes of training per model
Results land in the spectra-ch4seg volume under models/<arch>_s0.json.
"""
import sys

import modal

minutes = float(sys.argv[1]) if len(sys.argv) > 1 else 15
train = modal.Function.from_name("spectra-ch4seg", "train")
for arch in ("unet", "segformer"):
    c = train.spawn(arch, 0, minutes)
    print(arch, c.object_id)
