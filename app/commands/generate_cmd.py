import glob
from argparse import Namespace, ArgumentParser
from concurrent.futures import Future
from concurrent.futures.thread import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from ..config import (
    MMDesktopLayout,
    MMImageSet,
    load_profile,
    MMProfile,
    ALLOWED_EXTENSIONS,
)
from .command import Command, SubParsersAction
from ..render import render_image_set


class GenerateCommand(Command):
    def __init__(self, sub_parsers: SubParsersAction):
        super().__init__(sub_parsers, 'generate', 'Generate wallpapers')

    def register_arguments(self, parser: ArgumentParser):
        parser.add_argument(
            '-o', '--out-file-name',
            type=str,
            help=f'The file pattern to output the generated images to. (overrides profile setting)'
        )
        parser.add_argument(
            '--clear-output-dir',
            action='store_true',
            help='Delete all image files from the output parent dir before starting. (overrides profile setting)'
        )
        parser.add_argument(
            '--replace',
            action='store_true',
            help='Replace images in the target directory. (overrides profile setting)'
        )
        parser.add_argument(
            '--bake-icc',
            action='store_true',
            help='Bake monitor ICC profiles (Gnome users will want this). (overrides profile setting)'
        )
        parser.add_argument(
           '--max-workers',
            type=int,
            help='The maximum number of workers to use. (overrides profile setting)'
        )
        parser.add_argument(
            '--start-index',
            type=int,
            help='The starting index when using the "{index}" key in wallpaper names. (overrides profile setting)'
        )

    def execute(self, args: Namespace) -> int:
        self.logger.info(f'Loading config from {args.configuration}...')
        profile = load_profile(args.configuration)

        # Parameter overrides
        profile.out_file_name = args.out_file_name or profile.out_file_name
        profile.clear_output_dir = args.clear_output_dir or profile.clear_output_dir
        profile.replace_images = args.replace or profile.replace_images
        profile.bake_icc = args.bake_icc or profile.bake_icc
        profile.max_workers = args.max_workers or profile.max_workers
        profile.start_index = args.start_index or profile.start_index


        self.logger.info(f"""\
Configuration loaded:
  Screens: {len(profile.monitors)}
  Base image sets: {len(profile.image_sets)}
  Clear output dir: {'yes' if profile.clear_output_dir else 'no'}
  Replace images: {'yes' if profile.replace_images else 'no'}
  Max workers: {profile.max_workers}
  Bake ICC: {'yes' if profile.bake_icc else 'no'}
  Start index: {profile.start_index}
  Fit mode: {profile.fit_mode}
  Background color: {profile.background_color}
  Compression quality: {profile.compression_quality}
""")

        if profile.clear_output_dir:
            parent = Path(profile.out_file_name).parent
            if parent.is_dir() and parent.exists():
                g_ext = '|'.join(ALLOWED_EXTENSIONS)
                # noinspection none-function-assignment
                [f.unlink() for f in parent.glob(f"*.{{{g_ext}}}") if f.is_file()]

        with ThreadPoolExecutor(max_workers=profile.max_workers) as executor:
            futures: list[Future[None]] = []
            screen_layout = MMDesktopLayout(profile.monitors)

            image_total: int = 0
            set_index: int = profile.start_index
            for (i, o_set) in enumerate(profile.image_sets):
                expanded_sets = self.expand_image_set(o_set)
                self.logger.info(f"Image set {i} expanded to {len(expanded_sets)} images.")

                for s in expanded_sets:
                    future = executor.submit(
                        self.image_set_handler, profile, screen_layout, s, set_index)
                    futures.append(future)
                    set_index += 1

                image_total += len(expanded_sets)

            for future in futures:
                future.result()

            self.logger.info(f'Done, processed {image_total} images!')
            return 0

    @staticmethod
    def expand_image_set(image_set: MMImageSet) -> list[MMImageSet]:
        expanded_sets: list[MMImageSet] = []
        grid: dict[str, list[str]] = {}

        for (mon,path) in image_set.images.items():
            paths = glob.glob(path)
            grid[mon] = paths

        monitors = list(grid.keys())
        for combo in product(*grid.values()):
            resolved = dict(zip(monitors, combo))
            expanded_sets.append(MMImageSet(images=resolved))

        return expanded_sets

    def image_set_handler(
        self,
        profile: MMProfile,
        screen_layout: MMDesktopLayout,
        image_set: MMImageSet,
        index: int,
    ):
        set_output_path = Path(profile.out_file_name.format(index=index))
        if not profile.clear_output_dir and not profile.replace_images and set_output_path.exists():
            self.logger.info(f'Image {set_output_path} already exists, skipping generation.')
            return

        self.logger.info(f'Generating image {set_output_path}...')
        render_image_set(profile, image_set, screen_layout, set_output_path)
