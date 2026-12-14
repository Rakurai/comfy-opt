from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("comfy-opt")
except PackageNotFoundError:
    __version__ = "0.0.0+unknown"
