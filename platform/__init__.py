"""SafeLane platform package.

The package name is also used by Python's standard-library ``platform``
module. Re-exporting the standard-library attributes keeps third-party
libraries such as SQLAlchemy working while allowing ``platform.server`` to
be imported from this repository.
"""

from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sysconfig

_stdlib_platform_path = Path(sysconfig.get_paths()["stdlib"]) / "platform.py"
_stdlib_spec = spec_from_file_location("_safelane_stdlib_platform", _stdlib_platform_path)
if _stdlib_spec is None or _stdlib_spec.loader is None:
    raise ImportError(f"Unable to load standard-library platform module from {_stdlib_platform_path}")

_stdlib_platform = module_from_spec(_stdlib_spec)
_stdlib_spec.loader.exec_module(_stdlib_platform)

for _name, _value in vars(_stdlib_platform).items():
    if _name not in {"__name__", "__package__", "__spec__", "__loader__"}:
        globals().setdefault(_name, _value)

del _name, _value, _stdlib_platform, _stdlib_spec, _stdlib_platform_path
