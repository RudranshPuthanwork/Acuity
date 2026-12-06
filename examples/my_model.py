"""Template for testing your own vision model with Acuity.

    acuity try --model python:examples/my_model.py            # one sample task, prints the reply and the score
    acuity run --models python:examples/my_model.py --out results/mine

Replace the body of predict() with a call to your model. Acuity renders each task, calls predict() with the
image and the question, scores the reply against the answer computed by code, and moves the difficulty knob.
Replies are cached (keyed by this file's hash), so a rerun costs nothing and an edited file is asked again.

The placeholder below is a deliberately naive baseline so the template runs out of the box: it looks at the
image only to show how, and answers with the first option the question lists, or 0. Expect it to fail early.
"""
from __future__ import annotations

import re

from PIL import Image


def load():
    """Load weights once. Return anything; it is passed to nothing else, keep it in a global."""
    return


MODEL = load()


def predict(image: Image.Image, question: str) -> str:
    """image: the rendered task (RGB). question: what to answer, in plain words.
    Return just the answer: a number such as "42", or one of the options the question lists."""
    _width, _height = image.size  # your model sees the whole image; this baseline only reads its size
    options = re.search(r"Options: (.+?)\.", question)
    if options:
        return options.group(1).split(",")[0].strip()
    return "0"
