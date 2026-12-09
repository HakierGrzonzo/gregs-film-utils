from pathlib import Path

import numpy
from PIL import Image


class ImageWithMask:
    def __init__(self, source: str | Path | Image.Image) -> None:
        if isinstance(source, Image.Image):
            image = source
        else:
            image = Image.open(source)
        self.image = image.rotate(90, expand=True)
        self.trim_mask = self.image.convert("L").point(lambda p: 255 if p > 5 else 0)
        self.data = numpy.asarray(self.trim_mask)

    def rotate(self, angle: float):
        self.image = self.image.rotate(angle)
        self.trim_mask = self.trim_mask.rotate(angle)
        self.data = numpy.asarray(self.trim_mask)

    def crop(self, params: tuple[float, float, float, float]):
        self.image = self.image.crop(params)
        self.trim_mask = self.trim_mask.crop(params)
        self.data = numpy.asarray(self.trim_mask)
