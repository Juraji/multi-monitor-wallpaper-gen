import os
from enum import Enum
from pathlib import Path

from PIL.ImageCms import ImageCmsProfile
from pydantic import BaseModel, Field, model_validator

from app.config import GENERATED_OUT_DIR


class MMFitMode(Enum):
    CENTERED = 'NONE'
    COVER = 'COVER'
    CONTAIN = 'CONTAIN'


class MMMonitor(BaseModel):
    device_id: str = Field(description='Device ID')
    x_pos: int = Field(description='Screen x position')
    y_pos: int = Field(description='Screen y position')
    width: int = Field(description='Screen width', gt=0)
    height: int = Field(description='Screen height', gt=0)
    icc: Path | None = Field(description='Screen ICC location', default=None)

    __cms_profile: ImageCmsProfile | None = None

    @property
    def cms_profile(self) -> ImageCmsProfile | None:
        try:
            if self.icc and self.__cms_profile is None:
                with open(self.icc, 'rb') as f:
                    self.__cms_profile = ImageCmsProfile(f)
            return self.__cms_profile
        except Exception as e:
            raise RuntimeError(
                f'Failed to load CMS profile from {self.icc} for screen '
                f'{self.device_id}',
            ) from e


class MMDesktopLayout:
    monitors: list[MMMonitor]
    min_x: int
    min_y: int
    max_x: int
    max_y: int
    total_width: int
    total_height: int

    def __init__(self, screens: list[MMMonitor]):
        screens.sort(key=lambda s: (s.y_pos, s.x_pos))
        self.monitors = screens
        self.min_x = min(s.x_pos for s in screens)
        self.min_y = min(s.y_pos for s in screens)
        self.max_x = max(s.x_pos + s.width for s in screens)
        self.max_y = max(s.y_pos + s.height for s in screens)
        self.total_width = int(self.max_x - self.min_x)
        self.total_height = int(self.max_y - self.min_y)


class MMImageSet(BaseModel):
    images: dict[str, str] = Field(
        description='Paths to images to use; or glob patterns; per monitor',
        min_length=1,
    )


class MMProfile(BaseModel):
    monitors: list[MMMonitor] = Field(description='Screen list', default=[])
    background_color: str = Field(description='Background color', default='black')
    fit_mode: MMFitMode = Field(description='Image fit mode', default=MMFitMode.COVER)
    compression_quality: int = Field(description='Compression quality', default=100)
    out_file_name: str = Field(
        description='Output file name',
        default=GENERATED_OUT_DIR,
    )
    clear_output_dir: bool = Field(description='Delete all image files from the output parent dir before starting', default=False)
    replace_images: bool = Field(description='Replace images', default=False)
    bake_icc: bool = Field(description='Bake ICC', default=False)
    max_workers: int = Field(
        description='Max number of workers',
        gt=0,
        default=max(4, os.cpu_count() or 4),
    )
    start_index: int = Field(description='Start index', default=1)
    image_sets: list[MMImageSet] = Field(description='Image set list', default=[])

    @model_validator(mode='after')
    def validate_device_ids(self) -> 'MMProfile':
        # Images are assigned by monitor device ID, we need to check that all set ids
        # are known.
        device_ids = {m.device_id for m in self.monitors}
        for s in self.image_sets:
            for k in s.images.keys():
                if k not in device_ids:
                    raise ValueError(f'Image set contains an unknown device id ({k}).')
        return self
