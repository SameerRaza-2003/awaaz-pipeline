"""AwaazBench: a trilingual (English, Roman Urdu, Urdu) harassment-report dataset with
exact identifier spans, report labels and gold anonymised summaries."""

import os

# transformers >= 5 swaps in "hub kernels" by default; they need Triton, which has no Windows build.
os.environ.setdefault("USE_HUB_KERNELS", "0")
