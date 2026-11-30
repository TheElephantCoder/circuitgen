"""Convert GitHub theme-specific image pairs for PyPI package metadata."""
import re

from setuptools import Distribution, setup


THEME_IMAGE_PAIR = re.compile(
    r'<img\s+src="(?P<dark>[^"#]+)#gh-dark-mode-only"(?P<dark_attrs>[^>]*)>\s*'
    r'<img\s+src="(?P<light>[^"#]+)#gh-light-mode-only"(?P<light_attrs>[^>]*)>',
    re.IGNORECASE,
)


def pypi_description(readme: str) -> str:
    def replace_pair(match: re.Match[str]) -> str:
        return (
            "<picture>\n"
            f'  <source media="(prefers-color-scheme: dark)" srcset="{match["dark"]}">\n'
            f'  <source media="(prefers-color-scheme: light)" srcset="{match["light"]}">\n'
            f'  <img src="{match["light"]}"{match["light_attrs"]}>\n'
            "</picture>"
        )

    converted, count = THEME_IMAGE_PAIR.subn(replace_pair, readme)
    if count == 0 and ("#gh-dark-mode-only" in readme or "#gh-light-mode-only" in readme):
        raise RuntimeError("README.md contains an unmatched GitHub dark/light image reference")
    return converted


class CircuitGenDistribution(Distribution):
    def parse_config_files(self, filenames=None, ignore_option_errors=False):
        super().parse_config_files(filenames, ignore_option_errors)
        if self.metadata.long_description:
            self.metadata.long_description = pypi_description(self.metadata.long_description)


setup(distclass=CircuitGenDistribution)
