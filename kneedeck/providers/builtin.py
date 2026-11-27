"""Imports every built-in provider so that it registers itself. Order = default priority."""

from .navdata import lnm, ourairports  # noqa: F401
from .plans import files, local  # noqa: F401
from .charts import amdbgen, folders  # noqa: F401
from .weather import aviationweather  # noqa: F401
from .tiles import basemaps  # noqa: F401
from .terrain import globe, online  # noqa: F401
